"""Behavioral tests for image jobs and the ComfyUI transport boundary."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
import psutil

from build_manifest import GENERATION, TRAIN
from cytools_core import CyToolError, validate_parameters
from comfy import Client
import graphs
from settings import DEFAULTS, model_paths
from selection import suggestions
from tool import create_runtime
import updates
import zml_flux
import zml_sd15


def node(**properties):
    return {"input": {"required": properties}}


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, data=None, status=200):
        self.send_response(status)
        self.end_headers()
        if data is not None:
            self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        if self.path == "/object_info":
            self.reply(self.server.info)
        elif self.path == "/system_stats":
            self.reply({"system": {"ram_total": 1024, "api_key": "hidden"}, "devices": []})
        elif self.path == "/queue":
            running = [[1, self.server.current]] if self.server.hold and self.server.current else []
            self.reply({"queue_running": running, "queue_pending": []})
        elif self.path.startswith("/history/"):
            if self.server.hold:
                self.reply({})
            else:
                ident = self.path.rsplit("/", 1)[-1]
                self.reply({ident: {"status": {"completed": True, "status_str": "success"},
                                   "outputs": {"2": {"images": [{"filename": "server.png", "type": "output"}]}}}})
        elif self.path.startswith("/view?"):
            png = BytesIO()
            Image.new("RGB", (64, 64), "#499").save(png, format="PNG")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(png.getvalue())
        else:
            self.reply(status=404)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path == "/upload/image":
            self.server.uploaded.append(raw)
            self.reply({"subfolder": "unique", "name": "input.png"})
            return
        payload = json.loads(raw)
        if self.path == "/prompt":
            self.server.prompt = payload["prompt"]
            self.server.current = payload["prompt_id"]
            self.server.submitted.set()
            self.reply({"prompt_id": self.server.current})
        elif self.path == "/interrupt":
            self.server.interrupted.append(payload)
            self.reply()
        elif self.path in ("/free", "/queue"):
            self.reply()
        else:
            self.reply(status=404)


@contextmanager
def endpoint_fixture():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    server.info = {
        "LoadImage": node(image=[["input.png"]]),
        "SaveImage": {**node(images=["IMAGE"], filename_prefix=["STRING", {"default": "Image"}]), "output_node": True},
    }
    server.uploaded = []
    server.hold = False
    server.current = ""
    server.prompt = {}
    server.submitted = Event()
    server.interrupted = []
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class ImageStudioTests(unittest.TestCase):
    def test_model_roots_and_component_recipe(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / "mirror"
            unet = library / "models" / "unet"
            unet.mkdir(parents=True)
            direct = root / "Other Studio"
            direct.mkdir()
            config = {**DEFAULTS, "roots": [{"path": str(library), "category": "library"},
                                             {"path": str(direct), "category": "loras"}]}
            paths = model_paths(config, root / "main.py")["imagestudio"]
            self.assertEqual(paths["diffusion_models"], str(unet.resolve()))
            self.assertEqual(paths["loras"], str(direct.resolve()))
        info = {
            "UNETLoader": node(unet_name=[["qwen_image_edit_2511_fp8mixed.safetensors"]]),
            "CLIPLoader": node(clip_name=[["qwen_2.5_vl_7b_fp8_scaled.safetensors"]]),
            "VAELoader": node(vae_name=[["qwen_image_vae.safetensors"]]),
            "TextEncodeQwenImageEditPlus": node(),
        }
        self.assertEqual(suggestions(info, "txt2img", "auto"), [])
        candidate = suggestions(info, "img2img", "auto")[0]["parameters"]
        self.assertEqual(candidate["family"], "qwen_edit")
        self.assertEqual(candidate["vae"], "qwen_image_vae.safetensors")

    def test_generate_inpainting_applies_mask_lora_control_and_tile(self):
        params = validate_parameters({"checkpoint": "sd_xl_base.safetensors", "mode": "inpaint", "prompt": "A book",
             "image": "input.png", "mask": "mask.png", "controls": [{"model": "canny.safetensors", "image": "guide.png",
                 "preprocess": "canny", "low": 0.25, "start": 0.1, "end": 0.8}],
             "loras": [{"name": "shading.safetensors", "model_strength": 0.55}], "seed": 420,
             "tiled_vae": True, "tile_size": 256, "tile_overlap": 32, "inpaint_method": "conditioning",
             "batch": 2, "denoise": 0.42}, GENERATION)
        result, seed = graphs.generate(params, {}, {"image": "i", "mask": "m", "control_0": "g"}, "folder/image")
        self.assertEqual(seed, 420)
        by_type = {node["class_type"]: node["inputs"] for node in result.values()}
        self.assertEqual(by_type["LoraLoader"]["strength_model"], 0.55)
        self.assertEqual(by_type["ControlNetApplyAdvanced"]["end_percent"], 0.8)
        self.assertEqual(by_type["Canny"]["low_threshold"], 0.25)
        self.assertEqual(by_type["VAEDecodeTiled"]["tile_size"], 256)
        self.assertEqual(by_type["KSampler"]["denoise"], 0.42)
        self.assertIn("InpaintModelConditioning", by_type)
        self.assertEqual(by_type["RepeatLatentBatch"]["amount"], 2)

    def test_training_slot_depends_on_server_schema(self):
        params = validate_parameters({"checkpoint": "sd15.safetensors", "steps": 9, "rank": 4,
                                     "dataset": [{"image": "sample.png", "caption": "A book"}]}, TRAIN)
        info = {"TrainLoraNode": {**node(rank=["INT", {"default": 8}], steps=["INT", {"default": 1}],
                                         algorithm=[["LoRA"], {"default": "LoRA"}]),
                                  "output": ["MODEL", "LORA_MODEL", "LOSS_MAP", "INT"]}}
        graph = graphs.train(params, info, "input_folder", "train/adapter")
        trainer, save = list(graph.values())[-2:]
        self.assertEqual(trainer["inputs"]["steps"], 9)
        self.assertEqual(trainer["inputs"]["rank"], 4)
        self.assertEqual(save["inputs"]["lora"][1], 1)
        self.assertEqual(save["inputs"]["steps"][1], 3)

    def test_editor_workflow_conversion(self):
        info = {"LoadImage": node(image=[["test.png"]]),
                "SaveImage": node(images=["IMAGE"], filename_prefix=["STRING", {"default": "Default"}])}
        doc = {"nodes": [{"id": 1, "type": "LoadImage", "widgets_values": ["test.png", "image"]},
                         {"id": 2, "type": "SaveImage", "inputs": [{"name": "images", "link": 1}],
                          "widgets_values": ["Folder/result"]}], "links": [[1, 1, 0, 2, 0, "IMAGE"]]}
        prompt = graphs.workflow(doc, info)
        self.assertEqual(prompt["2"]["inputs"], {"images": ["1", 0], "filename_prefix": "Folder/result"})
        with self.assertRaisesRegex(CyToolError, "subgraph"):
            graphs.workflow({**doc, "definitions": {"subgraphs": [{}]}}, info)

    def test_remote_workflow_import_override_and_output(self):
        graph = {"1": {"class_type": "LoadImage", "inputs": {"image": "server_image.png"}},
                 "2": {"class_type": "SaveImage", "inputs": {"images": ["1", 0], "filename_prefix": "default"}}}
        with endpoint_fixture() as (server, url), TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "entrée source.png"
            Image.new("RGB", (8, 8), "blue").save(source)
            config = {**DEFAULTS, "profiles": {"remote": {"url": url}}}
            with patch("studio_runtime.read", return_value=config), create_runtime(folder / "jobs") as runtime:
                actor = runtime.authenticate(runtime.create_client("test", ("network", "filesystemExternal"))["token"])
                task = runtime.create_session(actor)["sessionId"]
                job = runtime.submit(actor, task, "run_workflow", {"profile": "remote", "graph": graph,
                      "uploads": [{"node": "1", "input": "image", "file": str(source)}],
                      "overrides": [{"node": "2", "input": "filename_prefix", "value": "renamed"}]})
                done = runtime.wait(actor, job["jobId"], timeout=20)
                self.assertEqual(done["state"], "Completed", done["error"])
                result = Path(done["outputs"]["assets"][0]["file"])
                self.assertTrue(result.is_relative_to(Path(done["workspace"])))
                self.assertEqual(done["outputs"]["assets"][0]["width"], 64)
                self.assertEqual(server.prompt["1"]["inputs"]["image"], "unique/input.png")
                self.assertEqual(server.prompt["2"]["inputs"]["filename_prefix"], "renamed")
                runtime.finish_task(actor, task)
                self.assertFalse(result.exists())
                self.assertTrue(source.exists())

    def test_targeted_interrupt_holds_until_engine_stops(self):
        with endpoint_fixture() as (server, url):
            server.hold = True
            cancel = Event()
            observed = []
            class Token:
                def check(self):
                    if cancel.is_set():
                        raise CyToolError("Cancelled", "Cancelled")
            class Context:
                cancellation = Token()
                def log(self, *_args, **_kw):
                    pass
                def progress(self, *_args, **_kw):
                    pass
            def work():
                try:
                    with Client(url, targeted=True) as client:
                        client.run({"1": {"class_type": "SaveImage", "inputs": {}}}, Context(), 30)
                except CyToolError as error:
                    observed.append(error.code)
            worker = Thread(target=work, daemon=True)
            worker.start()
            try:
                self.assertTrue(server.submitted.wait(5))
                cancel.set()
                deadline = time.monotonic() + 5
                while not server.interrupted and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertEqual(server.interrupted, [{"prompt_id": server.current}])
                self.assertTrue(worker.is_alive())
            finally:
                server.hold = False
                worker.join(timeout=5)
            self.assertEqual(observed, ["Cancelled"])

    def test_archive_rejects_traversal_and_can_restore(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            archive = folder / "bad.zip"
            with ZipFile(archive, "w") as zip_file:
                zip_file.writestr("app/../outside.py", "broken")
            with self.assertRaises(ValueError):
                updates.extract(archive, folder / "target", "v0.1.0")
            app, store = folder / "app", folder / "updates"
            app.mkdir()
            store.mkdir()
            new = store / "staged"
            new.mkdir()
            (app / "version").write_text("old")
            (new / "version").write_text("new")
            data = folder / "assets"
            data.write_text("user")
            with patch.object(updates, "APP", app), patch.object(updates, "UPDATES", store):
                backup = updates.activate(new)
                self.assertEqual((app / "version").read_text(), "new")
                updates.activate(backup)
                self.assertEqual((app / "version").read_text(), "old")
                self.assertEqual(data.read_text(), "user")


FLUX_WORKER_FIXTURE = """import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from PIL import Image

assert json.load(sys.stdin)["protocolVersion"] == "1.0"
parser = argparse.ArgumentParser()
for name in ("workspace", "output", "prompt-file", "weights", "control-image"):
    parser.add_argument("--" + name, type=Path)
for name in ("width", "height", "steps", "seed", "canny-low", "canny-high"):
    parser.add_argument("--" + name, type=int)
parser.add_argument("--guidance", type=float)
parser.add_argument("--decoder")
parser.add_argument("--lora", nargs=2, action="append", default=[])
args, _ = parser.parse_known_args()
prompt = args.prompt_file.read_text(encoding="utf-8")
if prompt == "cancel":
    child = subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(60)"])
    (args.workspace / "child-pid").write_text(str(child.pid), encoding="utf-8")
    time.sleep(60)
if prompt == "crash":
    print("PJRT DLL missing", file=sys.stderr)
    sys.exit(7)
size = (16, 16) if prompt == "bad size" else (args.width, args.height)
Image.new("RGB", size, "blue").save(args.output)
output = args.output.parent.parent.parent.parent / "outside.png" if prompt == "outside" else args.output
if prompt == "outside":
    Image.new("RGB", size, "blue").save(output)
assert prompt in ("Phare à l'aube — près de la mer", "bad size", "outside", "cpu fallback", "wrong storage")
report = dict(file=str(output), width=args.width, height=args.height, steps=args.steps,
              seed=args.seed, decoder=args.decoder,
              storage="e4m3" if prompt == "wrong storage" else json.loads((args.weights / "flux.json").read_text())["storage"],
              placement=dict(backend="cuda", pjrt="cpu" if prompt == "cpu fallback" else "iree_cuda",
                             device="NVIDIA GeForce RTX 3090", shards=1))
if args.control_image:
    assert args.control_image.resolve() != Path(os.environ["TEST_CANNY_SOURCE"])
    assert args.control_image.is_file()
    report.update(profile="canny_dev", guidance=args.guidance, canny_low=args.canny_low, canny_high=args.canny_high)
if args.lora:
    report["loras"] = []
    for file, raw_strength in args.lora:
        path = Path(file)
        assert path.is_file() and path.parent.parent.name == "loras", path
        strength = float(raw_strength)
        report["loras"].append(dict(name=path.name, strength=strength, modules=2 if strength else 0))
print(json.dumps(report))
"""


SD15_WORKER_FIXTURE = """
import json
import os
from pathlib import Path
import sys
from PIL import Image

args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
prompt = Path(args["--prompt-file"]).read_text("utf-8")
negative = Path(args["--negative-prompt-file"]).read_text("utf-8")
assert negative == "Évite le flou"
output = Path(args["--output"])
steps = int(args["--steps"])
details = {}
if "--image" in args:
    image_path, mask_path = Path(args["--image"]), Path(args["--mask"])
    assert image_path.resolve() != Path(os.environ["TEST_SD15_SOURCE"])
    assert mask_path.resolve() != Path(os.environ["TEST_SD15_MASK"])
    with Image.open(image_path) as source, Image.open(mask_path) as mask_image:
        image = source.convert("RGB")
        image.paste((91, 70, 49), mask=mask_image.convert("L"))
        width, height = image.size
        image.save(output)
    strength = float(args["--strength"])
    details = dict(strength=strength, effective_steps=int(steps * strength))
else:
    width, height = int(args["--width"]), int(args["--height"])
    Image.new("RGB", (width, height), (91, 70, 49)).save(output)
print(json.dumps(dict(file=str(output), width=width, height=height, steps=steps,
                      seed=int(args["--seed"]), guidance=float(args["--guidance"]), scheduler="ddim",
                      placement=dict(backend="cpu" if prompt == "CPU fallback" else "cuda",
                                     pjrt="iree_cuda", device="NVIDIA GeForce RTX 3090", shards=1), **details)))
"""


class StableDiffusionZmlTests(unittest.TestCase):
    def runtime_fixture(self, *, inpaint=False):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        paths = {name: root / name for name in zml_sd15.DIRECTORIES}
        for path in paths.values():
            path.mkdir()
        for name in zml_sd15.PROBES:
            probe = paths["bin_dir"] / "libraries" / name
            probe.parent.mkdir(parents=True, exist_ok=True)
            probe.touch()
        for name in ("clip", "unet", "vae", *(("encoder",) if inpaint else ())):
            (paths["weights"] / (name + ".safetensors")).touch()
        profile = "sd15-inpaint" if inpaint else "sd15"
        (paths["weights"] / "sd15.json").write_text(json.dumps(dict(profile=profile, storage="f32")), encoding="utf-8")
        for name in ("vocab.json", "merges.txt"):
            (paths["clip_tokenizer"] / name).touch()
        worker = root / "worker.py"
        worker.write_text(SD15_WORKER_FIXTURE, encoding="utf-8")
        config = root / "sd15-config.json"
        config.write_text(json.dumps(dict(python=sys.executable, launcher=str(worker),
                                          expected_cuda_device="RTX 3090",
                                          **{key: str(value) for key, value in paths.items()})), encoding="utf-8")
        env_name = zml_sd15.INPAINT_CONFIG_ENV if inpaint else zml_sd15.CONFIG_ENV
        self.enterContext(patch.dict(os.environ, {env_name: str(config)}))
        runtime = self.enterContext(create_runtime(root / "jobs"))
        self.enterContext(patch.dict(runtime.system, os="Windows", architecture="x64", computeBackends=["CUDA"]))
        self.enterContext(patch.object(runtime, "estimate_resources", return_value={}))
        permissions = ("filesystemExternal",) if inpaint else ()
        actor = runtime.authenticate(runtime.create_client("SD 1.5 fixture", permissions)["token"])
        session = runtime.create_session(actor, temporary=True)["sessionId"]
        return root, runtime, actor, session

    def test_studio_job_metadata_and_no_cpu_fallback(self):
        _, runtime, actor, session = self.runtime_fixture()
        params = dict(prompt="Phare à l’aube", negative="Évite le flou", width=192, height=128,
                      steps=4, guidance=6.25, seed=42)

        def run(parameters):
            job = runtime.submit(actor, session, "generate_sd15_zml", parameters)
            return runtime.wait(actor, job["jobId"], timeout=20)

        with self.assertRaises(CyToolError):
            run({**params, "width": 191})
        with patch.dict(os.environ, {zml_sd15.CONFIG_ENV: ""}):
            missing = run(params)
        self.assertEqual(missing["error"]["code"], "MissingRuntime")
        job = run(params)
        self.assertEqual(job["state"], "Completed", job["error"])
        result = job["outputs"]
        self.assertEqual((result["seed"], result["steps"], result["guidance"], result["scheduler"]),
                         (42, 4, 6.25, "ddim"))
        path = Path(result["assets"][0]["file"])
        self.assertEqual(path, Path(job["workspace"]) / "outputs/sd15.png")
        with Image.open(path) as image:
            self.assertEqual(image.size, (192, 128))
        fallback = run({**params, "prompt": "CPU fallback"})
        self.assertEqual(fallback["error"]["code"], "ProtocolError")
        runtime.finish_task(actor, session)
        self.assertFalse(path.exists())


    def test_inpaint_imports_files_and_keeps_pixels_outside_mask(self):
        root, runtime, actor, session = self.runtime_fixture(inpaint=True)
        image, mask, wrong_mask = root / "image à retoucher.png", root / "mask.png", root / "wrong-mask.png"
        Image.new("RGB", (128, 64), "blue").save(image)
        stencil = Image.new("L", (128, 64))
        stencil.paste(255, (30, 10, 60, 30))
        stencil.save(mask)
        Image.new("L", (64, 64)).save(wrong_mask)
        self.enterContext(patch.dict(os.environ, {"TEST_SD15_SOURCE": str(image), "TEST_SD15_MASK": str(mask)}))
        params = dict(prompt="Phare à l’aube", negative="Évite le flou", image=str(image), mask=str(mask),
                      steps=4, guidance=6.25, strength=0.75, seed=42)

        def run(**overrides):
            job = runtime.submit(actor, session, "inpaint_sd15_zml", {**params, **overrides})
            return runtime.wait(actor, job["jobId"], timeout=20)

        self.assertEqual(run(mask=str(wrong_mask))["error"]["code"], "InvalidImage")
        self.assertEqual(run(strength=0.1)["error"]["code"], "InvalidParameters")
        self.assertEqual(run(prompt="CPU fallback")["error"]["code"], "ProtocolError")
        job = run()
        self.assertEqual(job["state"], "Completed", job["error"])
        result = job["outputs"]
        self.assertEqual((result["strength"], result["effective_steps"], result["scheduler"]), (0.75, 3, "ddim"))
        path = Path(result["assets"][0]["file"])
        with Image.open(path) as output:
            self.assertEqual((output.getpixel((5, 5)), output.getpixel((40, 20))), ((0, 0, 255), (91, 70, 49)))
        runtime.finish_task(actor, session)
        self.assertFalse(path.exists())
        self.assertTrue(image.exists())
        self.assertTrue(mask.exists())


class FluxZmlTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.config = self.root / "flux-config.json"
        worker = self.root / "generate.py"
        worker.write_text(FLUX_WORKER_FIXTURE, encoding="utf-8")
        paths = {name: self.root / name for name in zml_flux.DIRECTORIES}
        for path in paths.values():
            path.mkdir()
        for name in (*zml_flux.PROBES, "taesd/taef1_probe.exe"):
            probe = paths["bin_dir"] / "libraries" / name
            probe.parent.mkdir(parents=True, exist_ok=True)
            probe.touch()
        for name in ("flux", "clip", "t5", "vae", "taef1"):
            (paths["weights"] / (name + ".safetensors")).touch()
        (paths["weights"] / "flux.json").write_text(
            '{"profile":"schnell","storage":"e4m3","t5_storage":"f16"}', encoding="utf-8")
        for directory, names in (("clip_tokenizer", ("vocab.json", "merges.txt")), ("t5_tokenizer", ("spiece.model",))):
            for name in names:
                (paths[directory] / name).touch()
        self.config.write_text(json.dumps(dict(python=sys.executable, launcher=str(worker),
                                              expected_cuda_device="RTX 3090", **{k: str(v) for k, v in paths.items()})),
                               encoding="utf-8")
        self.enterContext(patch.dict(os.environ, {zml_flux.CONFIG_ENV: str(self.config)}))
        self.runtime = self.enterContext(create_runtime(self.root / "jobs"))
        self.enterContext(patch.dict(self.runtime.system, os="Windows", architecture="x64", computeBackends=["CUDA"]))
        self.enterContext(patch.object(self.runtime, "estimate_resources", return_value={}))
        self.actor = self.runtime.authenticate(self.runtime.create_client("flux fixture", ())["token"])
        self.session = self.runtime.create_session(self.actor, temporary=True)["sessionId"]

    def submit(self, prompt, **options):
        return self.runtime.submit(self.actor, self.session, "generate_flux_zml",
                                   {"prompt": prompt, "width": 96, "height": 64, **options})

    def wait(self, job):
        return self.runtime.wait(self.actor, job["jobId"], timeout=20)

    def test_dispatch_and_cleanup_with_no_external_permissions(self):
        job = self.wait(self.submit("Phare à l'aube — près de la mer", seed=42, decoder="taef1"))
        self.assertEqual(job["state"], "Completed", job["error"])
        result = job["outputs"]
        self.assertEqual((result["seed"], result["steps"], result["decoder"]), (42, 4, "taef1"))
        self.assertEqual(result["placement"]["device"], "NVIDIA GeForce RTX 3090")
        asset = result["assets"][0]
        path = Path(job["workspace"]) / "outputs" / "flux.png"
        self.assertEqual(Path(asset["file"]), path)
        with Image.open(path) as image:
            self.assertEqual((image.format, image.mode, image.size), ("PNG", "RGB", (96, 64)))
        self.runtime.finish_task(self.actor, self.session)
        self.assertFalse(path.exists())

    def test_reject_invalid_request_configuration_and_worker_results(self):
        with self.assertRaises(CyToolError):
            self.submit("phare", width=95)
        with patch.dict(os.environ, {zml_flux.CONFIG_ENV: ""}):
            failed = self.wait(self.submit("phare"))
        self.assertEqual(failed["error"]["code"], "MissingRuntime")
        failed = self.wait(self.submit("   "))
        self.assertEqual(failed["error"]["code"], "InvalidParameters")
        for prompt, error in (("bad size", "ProtocolError"), ("outside", "ProtocolError"),
                              ("cpu fallback", "ProtocolError"), ("crash", "WorkerCrashed")):
            with self.subTest(prompt=prompt):
                job = self.wait(self.submit(prompt))
                self.assertEqual(job["state"], "Failed", job)
                self.assertEqual(job["error"]["code"], error, job["error"])
        self.assertIn("PJRT DLL missing", (Path(job["workspace"]) / "logs/worker-stderr.log").read_text(encoding="utf-8"))

    def test_canny_imports_the_image_and_checks_thresholds_and_backend(self):
        config = json.loads(self.config.read_text(encoding="utf-8"))
        weights = Path(config["weights"])
        (weights / "vae_encoder.safetensors").touch()
        (weights / "flux.json").write_text(
            '{"profile":"canny_dev","storage":"e4m3_scaled","t5_storage":"f16"}', encoding="utf-8")
        tokenizer = Path(config["t5_tokenizer"])
        (tokenizer / "spiece.model").unlink()
        (tokenizer / "tokenizer.json").touch()
        image = self.root / "image de contrôle.png"
        Image.new("RGB", (83, 71)).save(image)
        self.enterContext(patch.dict(os.environ, {zml_flux.CANNY_CONFIG_ENV: str(self.config),
                                                "TEST_CANNY_SOURCE": str(image)}))
        actor = self.runtime.authenticate(self.runtime.create_client("Canny fixture", ("filesystemExternal",))["token"])
        session = self.runtime.create_session(actor, temporary=True)["sessionId"]
        params = dict(prompt="Phare à l'aube — près de la mer", image=str(image), width=96, height=64,
                      steps=9, text_tokens=128, seed=42, guidance=24.5, canny_low=60, canny_high=210)

        def run(**overrides):
            job = self.runtime.submit(actor, session, "generate_flux_canny_zml", {**params, **overrides})
            return self.runtime.wait(actor, job["jobId"], timeout=20)

        self.assertEqual(run(canny_high=50)["error"]["code"], "InvalidParameters")
        self.assertEqual(run(prompt="cpu fallback")["error"]["code"], "ProtocolError")
        job = run()
        self.assertEqual(job["state"], "Completed", job["error"])
        output = job["outputs"]
        for key in ("seed", "steps", "guidance", "canny_low", "canny_high"):
            self.assertEqual(output[key], params[key])
        self.assertEqual((output["profile"], output["storage"]), ("canny_dev", "e4m3_scaled"))
        png = Path(output["assets"][0]["file"])
        with Image.open(png) as rendered:
            self.assertEqual((rendered.mode, rendered.size), ("RGB", (96, 64)))
        self.runtime.finish_task(actor, session)
        self.assertFalse(png.exists())
        self.assertTrue(image.exists())

    def test_scaled_fp8_storage_is_verified(self):
        weights = self.root / "weights/flux.json"
        config = json.loads(weights.read_text("utf-8"))
        config["storage"] = "e4m3_scaled"
        weights.write_text(json.dumps(config), encoding="utf-8")
        result = self.wait(self.submit("Phare à l'aube — près de la mer", seed=42))
        self.assertEqual(result["state"], "Completed", result["error"])
        self.assertEqual(result["outputs"]["storage"], "e4m3_scaled")
        wrong = self.wait(self.submit("wrong storage", seed=42))
        self.assertEqual(wrong["error"]["code"], "ProtocolError")

    def test_lora_stack_by_relative_name_and_strength(self):
        root = self.root / "loras"
        (root / "modèles").mkdir(parents=True)
        name = "modèles/été.safetensors"
        (root / name).touch()
        with self.assertRaises(CyToolError):
            self.submit("phare", loras=[{"name": name, "strength": 9.0}])
        missing_root = self.wait(self.submit("phare", loras=[{"name": name}]))
        self.assertEqual(missing_root["error"]["code"], "MissingRuntime")
        config = json.loads(self.config.read_text("utf-8"))
        config["lora_dir"] = str(root)
        self.config.write_text(json.dumps(config), encoding="utf-8")
        for invalid in ("../escape.safetensors", str(root / name), "modèles/été.pth"):
            with self.subTest(name=invalid):
                failed = self.wait(self.submit("phare", loras=[{"name": invalid}]))
                self.assertEqual(failed["error"]["code"], "InvalidParameters")
        no_file = self.wait(self.submit("phare", loras=[{"name": "missing.safetensors"}]))
        self.assertEqual(no_file["error"]["code"], "MissingInput")
        requests = [{"name": name, "strength": -0.000001}, {"name": name, "strength": 0}]
        done = self.wait(self.submit("Phare à l'aube — près de la mer", loras=requests))
        self.assertEqual(done["state"], "Completed", done["error"])
        self.assertEqual(done["outputs"]["loras"], [{**requests[0], "modules": 2}, {**requests[1], "modules": 0}])

    def test_cancellation_stops_descendants_before_task_cleanup(self):
        job = self.submit("cancel")
        marker = Path(job["workspace"]) / "child-pid"
        self.addCleanup(self.runtime.cancel, self.actor, job["jobId"])
        deadline = time.monotonic() + 15
        while not marker.is_file() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(marker.is_file(), self.runtime.get_job(self.actor, job["jobId"]))
        child = psutil.Process(int(marker.read_text(encoding="utf-8")))
        self.runtime.cancel(self.actor, job["jobId"])
        self.assertEqual(self.wait(job)["state"], "Cancelled")
        self.assertFalse(child.is_running())
        self.runtime.finish_task(self.actor, self.session)
        self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
