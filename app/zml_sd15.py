"""Run the local zml_lib Stable Diffusion 1.5 pipeline in an owned worker."""

import json
import os
from pathlib import Path
from secrets import randbits

from cytools_core import CyToolError
from cytools_core.workers import ProcessWorker
from PIL import Image


CONFIG_ENV = "IMAGESTUDIO_SD15_ZML_CONFIG"
INPAINT_CONFIG_ENV = "IMAGESTUDIO_SD15_INPAINT_ZML_CONFIG"
DIRECTORIES = ("bin_dir", "weights", "clip_tokenizer")
PROBES = ("stable_diffusion/sd15_probe.exe", "clip/clip_text_probe.exe")


def config_path(*, inpaint=False):
    return os.environ.get(INPAINT_CONFIG_ENV if inpaint else CONFIG_ENV)


def load_config(*, inpaint=False):
    env_name = INPAINT_CONFIG_ENV if inpaint else CONFIG_ENV
    profile = "sd15-inpaint" if inpaint else "sd15"
    configured = config_path(inpaint=inpaint)
    if not configured:
        raise CyToolError("MissingRuntime", f"Set {env_name} to the local {profile} configuration.", recoverable=True)
    try:
        source = Path(configured)
        if not source.is_absolute():
            raise ValueError(f"{env_name} must be an absolute path.")
        config = json.loads(source.read_text(encoding="utf-8-sig"))
        if not isinstance(config, dict):
            raise ValueError("Expected a JSON object.")
        paths = {}
        for name in ("python", "launcher", *DIRECTORIES):
            value = config.get(name)
            if not isinstance(value, str) or not Path(value).is_absolute():
                raise ValueError(f"{name} must be an absolute path.")
            target = Path(value).resolve(strict=True)
            if not (target.is_dir() if name in DIRECTORIES else target.is_file()):
                raise ValueError(f"{name} points to an invalid file or directory.")
            paths[name] = target
        device = config.get("expected_cuda_device", "")
        if not isinstance(device, str) or device != device.strip():
            raise ValueError("expected_cuda_device must be a CUDA device name or an empty string.")
        required = [paths["bin_dir"] / "libraries" / name for name in PROBES]
        required.extend(paths["weights"] / name for name in ("unet.safetensors", "clip.safetensors", "vae.safetensors"))
        if inpaint:
            required.append(paths["weights"] / "encoder.safetensors")
        required.extend(paths["clip_tokenizer"] / name for name in ("vocab.json", "merges.txt"))
        for path in required:
            if not path.is_file():
                raise ValueError(f"Missing SD 1.5 runtime file {path.name}.")
        weights = json.loads((paths["weights"] / "sd15.json").read_text(encoding="utf-8"))
        if weights != {"profile": profile, "storage": "f32"}:
            raise ValueError(f"Expected a prepared {profile} FP32 bundle.")
        return paths, device
    except (OSError, ValueError) as exc:
        raise CyToolError("MissingRuntime", f"Invalid SD 1.5 runtime configuration. {exc}", recoverable=True) from exc


def inpaint_dimensions(image, mask):
    try:
        with Image.open(image) as source, Image.open(mask) as stencil:
            if source.size != stencil.size:
                raise ValueError("Image and mask dimensions must match.")
            width, height = source.size
            if any(size < 64 or size > 512 or size % 64 for size in (width, height)):
                raise ValueError("Image dimensions must be multiples of 64 between 64 and 512.")
            source.verify()
            stencil.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise CyToolError("InvalidImage", str(exc)) from exc
    return width, height


def inpaint(context, parameters):
    return generate(context, parameters, inpaint=True)


def generate(context, parameters, *, inpaint=False):
    if not parameters["prompt"].strip():
        raise CyToolError("InvalidParameters", "Enter a prompt.")
    paths, device = load_config(inpaint=inpaint)
    seed = randbits(31) if parameters["seed"] < 0 else parameters["seed"]
    options = {"steps": parameters["steps"], "seed": seed, "guidance": parameters["guidance"]}
    expected = {"scheduler": "ddim"}
    node = "sd15-inpaint" if inpaint else "sd15"
    if inpaint:
        width, height = inpaint_dimensions(parameters["image"], parameters["mask"])
        strength = parameters["strength"]
        effective_steps = int(parameters["steps"] * strength)
        if effective_steps < 1:
            raise CyToolError("InvalidParameters", "Increase strength or steps to get at least one DDIM step.")
        options.update(image=parameters["image"], mask=parameters["mask"], strength=strength)
        expected.update(strength=strength, effective_steps=effective_steps)
    else:
        width, height = parameters["width"], parameters["height"]
        options.update(width=width, height=height)
    expected.update(width=width, height=height, steps=parameters["steps"], seed=seed, guidance=parameters["guidance"])
    output = context.path(f"outputs/{node}.png")
    command = [str(paths["python"]), "-B", "-X", "utf8", str(paths["launcher"]),
               "--workspace", str(context.workspace), "--output", str(output), "--backend", "cuda"]
    for name in ("prompt", "negative"):
        path = context.path(f"inputs/{name}.txt")
        path.write_text(parameters[name], encoding="utf-8", newline="")
        command.extend(["--prompt-file" if name == "prompt" else "--negative-prompt-file", str(path)])
    options.update({name: paths[name] for name in DIRECTORIES})
    for name, value in options.items():
        command.extend(["--" + name.replace("_", "-"), str(value)])
    if device:
        command.extend(["--expected-device", device])
    context.progress(5, currentStep="Generating with Stable Diffusion 1.5")
    report = ProcessWorker(command, idle_timeout=3600).run(context, {})
    context.progress(95, currentStep="Checking the Stable Diffusion image")

    try:
        if not isinstance(report, dict) or not isinstance(report.get("file"), str):
            raise ValueError("Missing worker output path.")
        reported = Path(report["file"])
        if not reported.is_absolute() or reported.resolve(strict=True) != output:
            raise ValueError("Unexpected worker output path.")
        if any(report.get(key) != value for key, value in expected.items()):
            raise ValueError("Unexpected generation metadata.")
        placement = report.get("placement")
        if (not isinstance(placement, dict) or placement.get("backend") != "cuda"
                or placement.get("pjrt") != "iree_cuda" or type(placement.get("shards")) is not int
                or placement["shards"] != 1):
            raise ValueError("Unexpected CUDA output placement.")
        actual = placement.get("device")
        if not isinstance(actual, str) or not actual or device.casefold() not in actual.casefold():
            raise ValueError("Unexpected CUDA device.")
        with Image.open(output) as image:
            if (image.format, image.mode, image.size) != ("PNG", "RGB", (width, height)):
                raise ValueError("Unexpected image format or dimensions.")
            image.verify()
    except (OSError, ValueError, SyntaxError) as exc:
        raise CyToolError("ProtocolError", f"Invalid SD 1.5 worker result. {exc}") from exc

    context.progress(100, currentStep="Completed")
    result = {"assets": [{"file": str(output), "name": output.name, "node": node,
                         "mimeType": "image/png", "width": width, "height": height}],
              "seed": seed, "steps": expected["steps"], "guidance": expected["guidance"], "scheduler": "ddim",
              "placement": {"backend": "cuda", "pjrt": "iree_cuda", "device": actual, "shards": 1}}
    if inpaint:
        result.update(strength=expected["strength"], effective_steps=expected["effective_steps"])
    return result
