"""Run the local zml_lib FLUX.1 pipelines in an owned worker."""
from decimal import Decimal
import json
import os
from pathlib import Path
from secrets import randbits

from cytools_core import CyToolError
from cytools_core.workers import ProcessWorker
from PIL import Image


CONFIG_ENV = "IMAGESTUDIO_FLUX_ZML_CONFIG"
CANNY_CONFIG_ENV = "IMAGESTUDIO_FLUX_CANNY_ZML_CONFIG"
DIRECTORIES = ("bin_dir", "weights", "clip_tokenizer", "t5_tokenizer")
PROBES = ("flux1/flux1_probe.exe", "clip/clip_text_probe.exe", "t5/t5_encoder.exe")


def config_path(*, canny=False):
    return os.environ.get(CANNY_CONFIG_ENV if canny else CONFIG_ENV)


def load_config(decoder, *, needs_loras=False, canny=False):
    config_env = CANNY_CONFIG_ENV if canny else CONFIG_ENV
    configured = config_path(canny=canny)
    if not configured:
        raise CyToolError("MissingRuntime", f"Set {config_env} to the local FLUX.1 runtime configuration.",
                          recoverable=True)
    try:
        path = Path(configured)
        if not path.is_absolute():
            raise ValueError(f"{config_env} must be an absolute path.")
        config = json.loads(path.read_text(encoding="utf-8-sig"))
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
        if needs_loras:
            value = config.get("lora_dir")
            if not isinstance(value, str) or not Path(value).is_absolute():
                raise ValueError("Set lora_dir to an absolute local model directory.")
            paths["lora_dir"] = Path(value).resolve(strict=True)
            if not paths["lora_dir"].is_dir():
                raise ValueError("lora_dir must be a directory.")
        device = config.get("expected_cuda_device", "")
        if not isinstance(device, str) or device != device.strip():
            raise ValueError("expected_cuda_device must be a CUDA device name or an empty string.")
        probes = (*PROBES, "taesd/taef1_probe.exe") if decoder == "taef1" else PROBES
        required_paths = [paths["bin_dir"] / "libraries" / name for name in probes]
        required_paths.extend(paths["weights"] / name for name in (
            "flux.json", "clip.safetensors", "t5.safetensors", "flux.safetensors", decoder + ".safetensors",
        ))
        if canny:
            required_paths.append(paths["weights"] / "vae_encoder.safetensors")
        required_paths.extend((paths["clip_tokenizer"] / "vocab.json", paths["clip_tokenizer"] / "merges.txt"))
        if not any((paths["t5_tokenizer"] / name).is_file() for name in ("spiece.model", "tokenizer.json")):
            raise ValueError("Missing the T5 tokenizer model.")
        for target in required_paths:
            if not target.is_file():
                raise ValueError(f"Missing FLUX.1 runtime file {target.name}.")
        weights = json.loads((paths["weights"] / "flux.json").read_text(encoding="utf-8"))
        profile = "canny_dev" if canny else "schnell"
        if (not isinstance(weights, dict) or weights.get("profile") != profile
                or weights.get("t5_storage") != "f16" or weights.get("storage") not in ("e4m3", "e4m3_scaled")):
            raise ValueError(f"Expected a {profile} E4M3 or scaled E4M3 bundle with an FP16 T5 encoder.")
        return paths, device, weights["storage"]
    except (OSError, ValueError) as exc:
        raise CyToolError("MissingRuntime", f"Invalid FLUX.1 runtime configuration. {exc}",
                          recoverable=True) from exc


def resolve_loras(entries, root):
    paths = []
    for entry in entries:
        name = entry["name"]
        relative = Path(name)
        if relative.anchor or ":" in name or ".." in relative.parts or relative.suffix.lower() != ".safetensors":
            raise CyToolError("InvalidParameters", "Use a relative LoRA .safetensors path in lora_dir.")
        try:
            path = (root / relative).resolve(strict=True)
        except OSError as exc:
            raise CyToolError("MissingInput", f"LoRA file unavailable: {name}", recoverable=True) from exc
        if not path.is_relative_to(root) or not path.is_file():
            raise CyToolError("InvalidParameters", "LoRA files must stay inside the configured lora_dir.")
        paths.append(path)
    return paths


def generate_canny(context, parameters):
    return generate(context, parameters, canny=True)


def generate(context, parameters, *, canny=False):
    prompt = parameters["prompt"]
    if not prompt.strip():
        raise CyToolError("InvalidParameters", "Enter a prompt.")
    width, height = parameters["width"], parameters["height"]
    steps = parameters["steps"]
    decoder = "vae" if canny else parameters["decoder"]
    seed = randbits(31) if parameters["seed"] < 0 else parameters["seed"]
    entries = parameters.get("loras", [])
    control = {key: parameters[key] for key in ("guidance", "canny_low", "canny_high")} if canny else {}
    if canny and control["canny_low"] >= control["canny_high"]:
        raise CyToolError("InvalidParameters", "The lower Canny threshold must be smaller than the upper threshold.")
    paths, device, storage = load_config(decoder, needs_loras=bool(entries), canny=canny)
    if canny:
        try:
            with Image.open(parameters["image"]) as source:
                if source.format not in ("PNG", "JPEG", "WEBP"):
                    raise ValueError("Use a PNG, JPEG or WebP control image.")
                source.verify()
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            raise CyToolError("InvalidImage", str(exc)) from exc
    adapters = resolve_loras(entries, paths["lora_dir"]) if entries else []
    prompt_file = context.path("inputs/flux-prompt.txt")
    prompt_file.write_text(prompt, encoding="utf-8", newline="")
    output = context.path("outputs/flux.png")
    command = [str(paths["python"]), "-B", "-X", "utf8", str(paths["launcher"]),
               "--workspace", str(context.workspace), "--prompt-file", str(prompt_file),
               "--output", str(output), "--backend", "cuda", "--decoder", decoder,
               "--width", str(width), "--height", str(height), "--steps", str(steps),
               "--seed", str(seed), "--text-tokens", str(parameters["text_tokens"])]
    for name in DIRECTORIES:
        command.extend(["--" + name.replace("_", "-"), str(paths[name])])
    if device:
        command.extend(["--expected-device", device])
    for entry, path in zip(entries, adapters, strict=True):
        strength = format(Decimal(str(entry["strength"])), "f")
        command.extend(["--lora", str(path), strength])
    if canny:
        command.extend(["--control-image", parameters["image"]])
        for key, value in control.items():
            command.extend(["--" + key.replace("_", "-"), str(value)])
    context.progress(5, currentStep="Generating with FLUX.1 Canny Dev" if canny else "Generating with FLUX.1 Schnell")
    report = ProcessWorker(command, idle_timeout=3600).run(context, {})
    context.progress(95, currentStep="Checking the FLUX.1 image")

    try:
        if not isinstance(report, dict) or not isinstance(report.get("file"), str):
            raise ValueError("Missing worker output path.")
        reported_file = Path(report["file"])
        if not reported_file.is_absolute() or reported_file.resolve(strict=True) != output:
            raise ValueError("Unexpected worker output path.")
        if tuple(report.get(key) for key in ("width", "height", "steps", "seed", "decoder")) != (
                width, height, steps, seed, decoder):
            raise ValueError("Unexpected generation metadata.")
        if report.get("storage", "e4m3") != storage:
            raise ValueError("FLUX.1 runner reported a different weight storage profile.")
        if canny and (report.get("profile") != "canny_dev" or any(report.get(key) != value for key, value in control.items())):
            raise ValueError("Unexpected Canny conditioning metadata.")
        loaded = report.get("loras", [])
        if not isinstance(loaded, list) or len(loaded) != len(entries):
            raise ValueError("Unexpected LoRA results.")
        lora_results = []
        for entry, path, actual in zip(entries, adapters, loaded, strict=True):
            if (not isinstance(actual, dict) or actual.get("name") != path.name
                    or actual.get("strength") != entry["strength"] or type(actual.get("modules")) is not int
                    or actual["modules"] < 0 or (actual["modules"] == 0) != (entry["strength"] == 0)):
                raise ValueError("Unexpected LoRA metadata.")
            lora_results.append({"name": entry["name"], "strength": entry["strength"], "modules": actual["modules"]})
        placement = report.get("placement")
        if (not isinstance(placement, dict) or placement.get("backend") != "cuda"
                or placement.get("pjrt") != "iree_cuda" or type(placement.get("shards")) is not int
                or placement["shards"] != 1):
            raise ValueError("Unexpected CUDA output placement.")
        actual_device = placement.get("device")
        if not isinstance(actual_device, str) or not actual_device or device.casefold() not in actual_device.casefold():
            raise ValueError("Unexpected CUDA device.")
        with Image.open(output) as image:
            if (image.format, image.mode, image.size) != ("PNG", "RGB", (width, height)):
                raise ValueError("Unexpected image format or dimensions.")
            image.verify()
    except (ValueError, OSError, SyntaxError) as exc:
        raise CyToolError("ProtocolError", f"Invalid FLUX.1 worker result. {exc}") from exc

    context.progress(100, currentStep="Completed")
    result = {"assets": [{"file": str(output), "name": output.name, "node": "flux1-canny" if canny else "flux1",
                          "mimeType": "image/png", "width": width, "height": height}],
              "seed": seed, "steps": steps, "decoder": decoder, "storage": storage,
              "placement": {"backend": "cuda", "pjrt": "iree_cuda", "device": actual_device, "shards": 1}}
    if canny:
        result.update(profile="canny_dev", **control)
    if lora_results:
        result["loras"] = lora_results
    return result
