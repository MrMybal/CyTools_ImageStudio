# SPDX-License-Identifier: AGPL-3.0-only
"""Adaptive tiled restoration on the accelerator selected by ComfyUI."""
from contextlib import nullcontext
import logging
from math import isqrt

import torch

from comfy import model_management as mm
from comfy import utils

MAX_PIXELS = 96_000_000
LOGGER = logging.getLogger(__name__)


def available(device):
    try:
        return int(mm.get_free_memory(device))
    except (AttributeError, TypeError, RuntimeError, ValueError):
        return None


def working_budget(device, percent):
    free = available(device)
    if free is None:
        return None
    reserve = int(mm.extra_reserved_memory()) if device.type != "cpu" and hasattr(mm, "extra_reserved_memory") else 0
    return max(0, free - reserve) * percent // 100


def choose_dtype(model, device, precision):
    if precision == "fp32" or device.type not in {"cuda", "xpu"}:
        if precision in {"fp16", "bf16"}:
            raise ValueError(f"{precision} restoration is unavailable on {device.type}; use Auto or FP32.")
        return None

    supports_fp16 = model.supports_half and mm.should_use_fp16(device)
    supports_bf16 = model.supports_bfloat16 and mm.should_use_bf16(device)
    if precision == "auto":
        return torch.bfloat16 if supports_bf16 else torch.float16 if supports_fp16 else None
    if precision == "bf16" and supports_bf16:
        return torch.bfloat16
    if precision == "fp16" and supports_fp16:
        return torch.float16
    raise ValueError(f"The selected model and device do not support {precision} restoration.")


class AdaptiveUpscale:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "upscale_model": ("UPSCALE_MODEL",),
            "image": ("IMAGE",),
            "tile_size": ("INT", {"default": 0, "min": 0, "max": 4096, "step": 64}),
            "overlap": ("INT", {"default": 32, "min": 0, "max": 128, "step": 8}),
            "memory_percent": ("INT", {"default": 75, "min": 20, "max": 95, "step": 5}),
            "precision": (["auto", "fp32", "fp16", "bf16"],),
            "output_device": (["auto", "cpu", "accelerator"],),
            "preserve_resolution": ("BOOLEAN", {"default": False}),
        }}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "apply"
    CATEGORY = "image/restoration"

    @torch.inference_mode()
    def apply(self, upscale_model, image, tile_size, overlap, memory_percent,
              precision, output_device, preserve_resolution):
        patcher = upscale_model.patcher
        device = patcher.load_device
        if output_device == "accelerator" and device.type == "cpu":
            raise ValueError("The selected ComfyUI runtime is using CPU. Choose Auto or CPU output memory.")
        dtype = choose_dtype(upscale_model, device, precision)
        samples = image.movedim(-1, -3)
        if samples.shape[1] != 3:
            raise ValueError("The restoration model expects a three-channel RGB image.")
        scale = int(upscale_model.scale)
        if scale < 1 or preserve_resolution and scale != 1:
            raise ValueError("Artifact removal and detail enhancement need a native 1× restoration model.")
        height, width = samples.shape[-2:]
        if samples.shape[0] * height * width * scale**2 > MAX_PIXELS:
            raise ValueError("The model's native output exceeds 96 megapixels. Use a smaller input or a lower-native-scale model.")

        # Tiled blending uses a float32 RGB output plus a float32 weight plane.
        frame_pixels = height * width * scale**2
        output_bytes = frame_pixels * (samples.shape[0] * 12 + 4)
        budget = working_budget(device, memory_percent)
        work_bytes_per_pixel = 3 * (2 if dtype else 4) * scale * 384
        tile = tile_size
        if not tile:
            tile = 512 if budget is None else max(128, min(4096, isqrt(max(0, budget) // work_bytes_per_pixel) // 64 * 64))
            if device.type == "cpu":
                tile = min(tile, 512)
        if tile < 128 or (tile_size and overlap * 2 >= tile):
            raise ValueError("Use a tile of at least 128 pixels and overlap below half the tile size.")

        # Keep the full input where it is. Only tiles go to the model device.
        working_tile = min(width, tile) * min(height, tile)
        resident = output_device == "accelerator" or (
            output_device == "auto" and device.type != "cpu" and budget is not None
            and output_bytes * 4 < budget and output_bytes + work_bytes_per_pixel * working_tile < budget
        )
        result_device = device if resident else torch.device("cpu")

        def forward(pixels):
            mm.throw_exception_if_processing_interrupted()
            autocast = torch.autocast(device_type=device.type, dtype=dtype) if dtype else nullcontext()
            with autocast:
                return upscale_model(pixels.to(device=device, dtype=upscale_model.dtype)).float()

        attempt = tile
        while True:
            over = min(overlap, (attempt - 1) // 2)
            LOGGER.info("ImageStudio restoration device=%s tile=%s overlap=%s precision=%s output=%s",
                        device, attempt, over, dtype or torch.float32, result_device)
            progress = utils.ProgressBar(samples.shape[0] * utils.get_tiled_scale_steps(width, height, attempt, attempt, over))
            try:
                memory_required = work_bytes_per_pixel * min(width, attempt) * min(height, attempt)
                if result_device.type != "cpu":
                    memory_required += output_bytes
                mm.load_models_gpu([patcher], memory_required=memory_required, force_full_load=True)
                image_out = utils.tiled_scale(samples, forward, tile_x=attempt, tile_y=attempt, overlap=over,
                                              upscale_amount=scale, output_device=result_device, pbar=progress)
                break
            except Exception as error:
                mm.raise_non_oom(error)
                if result_device.type != "cpu" and output_device == "auto":
                    result_device = torch.device("cpu")
                elif attempt > 128:
                    attempt = max(128, attempt // 2)
                else:
                    raise
            mm.soft_empty_cache()
        return (image_out.movedim(-3, -1).clamp_(0, 1),)


NODE_CLASS_MAPPINGS = {"CyToolsAdaptiveUpscale": AdaptiveUpscale}
NODE_DISPLAY_NAME_MAPPINGS = {"CyToolsAdaptiveUpscale": "ImageStudio Adaptive Restoration"}
