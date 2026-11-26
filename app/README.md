# CyTools_ImageStudio development

The desktop, CLI and MCP entry points use the same CyToolsCore 0.12.0 runtime. The app uses the native CyMCPSDK communication wheel, Dear ImGui and the CyUI Python modules. ComfyUI runs independently, either as a process owned by the runtime or as a configured HTTP(S) endpoint.

## Build and run

On Windows x64, place the platform Core wheel in `app/packages` or pass `-CoreWheel` to `app/Install.ps1`. Use a local Python 3.11+ and run the launcher build from a Visual Studio 2022 x64 developer environment.

```powershell
powershell -ExecutionPolicy Bypass -File app/Install.ps1
app\Build-Windows.cmd
.\runtime\python\Scripts\python.exe app\build_manifest.py
.\runtime\python\Scripts\cytools.exe validate app\CyTool.json
.\runtime\python\Scripts\python.exe -m unittest discover -s app -p test_imagestudio.py -v
```

The default settings are under `data/settings`. Model and image assets, job state, caches, and private Python installations are excluded from source distribution. Build the Core platform wheel using the SDK’s native instructions for each operating system.

### CyToolsCore platform wheel

Use a CyToolsCore 0.12.0 wheel built for the target operating system and architecture. For a source build, follow the [CyToolsCore native communication guide](https://github.com/MrMybal/CyToolsCore/blob/main/Docs/NativeCommunication.md) to build the native library and package the wheel. Pass that file to `app/Install.ps1 -CoreWheel` on Windows or to `sh app/install_linux.sh` on Linux.

The Windows executable loads `app/desktop.py` with the Python environment installed under `runtime/python`. Rebuilding the executable requires the Visual Studio C++ toolchain. Normal installs can use the executable from the repository.

- `studio_runtime.py` registers jobs, imports and workers.
- `engine.py` installs and launches ComfyUI and writes its model path configuration.
- `comfy.py` connects to the self-hosted ComfyUI API and tracks the accepted prompt through completion.
- `graphs.py` builds image and training graphs and converts standard editor workflows.
- `studio_ui.py` and `canvas_ui.py` provide the CyUI workspace.

## Native Stable Diffusion 1.5

In **Advanced operations**, use the Stable Diffusion 1.5 ZML operation to generate a PNG from a prompt and optional negative prompt. The Windows x64 operation uses a local FP32 bundle containing CLIP-L, the U-Net and the VAE. DDIM defaults to 25 steps. Width and height each accept multiples of 64 from 64 through 512. [Prepare and validate the ZML bundle](https://github.com/MrMybal/zml_lib/tree/main/libraries/stable_diffusion)

Set IMAGESTUDIO_SD15_ZML_CONFIG to the absolute path of a JSON file with the following fields. Use absolute local paths.

```json
{
  "python": "D:/path/to/python.exe",
  "launcher": "D:/AI/zml_lib/libraries/stable_diffusion/generate.py",
  "bin_dir": "D:/path/to/zml-binaries",
  "weights": "D:/models/sd15-f32",
  "clip_tokenizer": "D:/models/sd15-tokenizer",
  "expected_cuda_device": "RTX 3090"
}
```

The same operation accepts a JSON parameter file from the CLI.

```json
{
  "prompt": "A red lighthouse by the sea at dawn",
  "negative": "blur",
  "width": 512,
  "height": 512,
  "steps": 4,
  "guidance": 7.5,
  "seed": 42
}
```

```powershell
& $studioPython -B .\app\tool.py invoke generate_sd15_zml --backend zml-cuda --params-file $parameters --export-dir $export --timeout 900
```

On a Windows RTX 3090, this request produced the same RGB PNG through the CLI and the direct ZML launcher. Both runs used iree_cuda and produced SHA-256 cefa7634d08b5773f73c825088ec504c8086b00e6e30a22f30e7d768e3ed3e05.

### SD 1.5 Inpainting

Set the IMAGESTUDIO_SD15_INPAINT_ZML_CONFIG environment variable to a separate JSON file with the same fields shown above. Set its launcher to zml_lib/libraries/stable_diffusion/inpaint.py and weights to the sd15-inpaint FP32 bundle. [Prepare and validate the Inpainting bundle](https://github.com/MrMybal/zml_lib/tree/main/libraries/stable_diffusion#sd-15-inpainting)

The CLI and **Advanced operations** expose inpaint_sd15_zml. Supply local paths to a source image and a grayscale mask of the same dimensions. Each dimension must be a multiple of 64 from 64 to 512. The runtime imports both as task-owned copies. Mask levels 128–255 are retouched. The output preserves the source RGB pixels outside the mask. Strength defaults to 1 and the result reports the number of DDIM steps actually used.

```json
{
  "image": "D:/images/landscape.png",
  "mask": "D:/images/mask.png",
  "prompt": "A red lighthouse by the sea at dawn",
  "negative": "blur",
  "steps": 4,
  "strength": 0.75,
  "guidance": 7.5,
  "seed": 42
}
```

For direct CLI use, supply a local client credential with the filesystemExternal permission through CYTOOLS_TOKEN. The following example provisions a client for image import and keeps its token out of the terminal output.

```powershell
$client = & $studioPython -B .\app\tool.py create-client --name 'ImageStudio inpainting' --permission filesystemExternal | ConvertFrom-Json
$previousToken = $env:CYTOOLS_TOKEN
try {
    $env:CYTOOLS_TOKEN = $client.token
    & $studioPython -B .\app\tool.py invoke inpaint_sd15_zml --backend zml-cuda --params-file $parameters --export-dir $export --timeout 900
} finally {
    $env:CYTOOLS_TOKEN = $previousToken
}
```

With the official checkpoint on Windows and the RTX 3090, the CLI and direct ZML produced byte-identical 512 × 512 PNGs. Both used iree_cuda and changed 20,729 masked pixels while preserving every pixel outside the mask. The SHA-256 was 8588ef4401c511897752f8b81c38cf57449384331421fb1dd250ec84fd2fdb36.

## Native FLUX.1 Schnell

ImageStudio runs the FLUX.1 Schnell ZML pipeline on Windows x64 CUDA. In **Advanced operations**, select the FLUX.1 Schnell ZML operation. The operation uses a local E4M3 Schnell bundle with CLIP-L, FP16 T5 XXL and the official VAE. TAEF1 is an optional preview decoder. The default sampler runs four Euler steps. This operation accepts text-to-image requests with one PNG per job.

Use the [zml_lib FLUX guide](https://github.com/MrMybal/zml_lib/tree/main/libraries/flux1) to build the probes, prepare the local ComfyUI Schnell checkpoint and configure the PJRT and IREE compiler DLLs for your CUDA device. The Schnell checkpoint is Apache-2.0. Consult the model card and license before obtaining weights. Prepare a Python environment for the ZML launcher with NumPy, Pillow, Transformers and SentencePiece. Checkpoint conversion also uses PyTorch. Weights and tokenizers stay in their local directories.

Set the following machine configuration before starting ImageStudio or its CLI/MCP host. Replace the example values with absolute paths from your own installation. For a TAEF1 preview, build the `taef1_probe` executable and include the TAEF1 weights when preparing the bundle.

```powershell
$config = @{
    python = 'D:\AI\ComfyUI\.venv\Scripts\python.exe'
    launcher = 'D:\AI\zml_lib\libraries\flux1\generate.py'
    bin_dir = 'D:\path\to\zml\bin'
    weights = 'D:\path\to\prepared\schnell'
    clip_tokenizer = 'D:\path\to\clip-vit-large-patch14'
    t5_tokenizer = 'D:\path\to\t5-v1_1-xxl'
    expected_cuda_device = 'RTX 3090'
}
$env:IMAGESTUDIO_FLUX_ZML_CONFIG = 'D:\path\to\flux-zml.json'
$config | ConvertTo-Json | Set-Content -LiteralPath $env:IMAGESTUDIO_FLUX_ZML_CONFIG -Encoding UTF8
```

The host inherits the CUDA variables used by zml_lib. The optional `expected_cuda_device` string checks the reported CUDA device by name. The application always verifies `iree_cuda` placement. Only the operator configuration selects the executable, model bundle and tokenizer paths. ImageStudio uses its existing job workspace for intermediate files and can export the PNG before cleaning the task.

Save the following request to a JSON file. Set `$parameters` to its path and `$destination` to an absolute export directory.

```json
{"prompt":"A red lighthouse by the sea at dawn.","width":96,"height":64,"steps":4,"text_tokens":16,"seed":42,"decoder":"vae"}
```

Run from the ImageStudio repository root.

```powershell
& .\runtime\python\Scripts\python.exe app\tool.py invoke generate_flux_zml `
    --params-file $parameters --export-dir $destination --timeout 600
```

The corresponding MCP tool is `op_generate_flux_zml`. Its response includes the job-owned PNG, the effective seed, the number of steps, the decoder and CUDA placement. The operation uses no network or external-file input permission. To retain the image from an MCP task, call `cy_export_job` before `cy_finish_task`.

### Scaled FP8 denoiser

To use a Schnell E4M3FN checkpoint with scalar weight scales, prepare it with `zml_lib/libraries/flux1/prepare.py`. Use `--denoiser` for a separate ComfyUI/BFL diffusion model and `--source` for the combined Schnell checkpoint that supplies CLIP-L, T5 and VAE. Set `weights` in the ImageStudio configuration to the prepared directory. The CLI uses `generate_flux_zml` and reports `"storage": "e4m3_scaled"` in its result. ZML applies the weight scales during FP32 dequantization.

The 1024 × 1024 request below was verified on the RTX 3090 with the losslessly repacked test bundle. The 312 scaled matrices produced the SHA-256 listed for the original FP8 reference.

### Denoiser LoRAs

Set `lora_dir` in the FLUX runtime configuration to the absolute path of your local LoRA directory, such as the `models\loras` directory used by your ComfyUI installation. Use model paths relative to that directory in the request. The ZML runner loads local SafeTensors and reports each adapter's strength and the number of target projections it applied. Set a strength of `0` to disable an adapter. Multiple entries apply in request order.

```json
{"prompt":"A red lighthouse by the sea at dawn.","width":96,"height":64,"steps":4,"text_tokens":16,"seed":42,"decoder":"vae","loras":[{"name":"flux-schnell-lora.safetensors","strength":0.8}]}
```

Save this request to `$parameters` and invoke `generate_flux_zml` with the same CLI command above. LoRA settings are also available in the **Advanced operations** JSON form.

For the 1024 × 1024 Octree LoRA test, set both dimensions to 1024 and `text_tokens` to 256 in the LoRA request above. Use `--timeout 1800`. On the RTX 3090, the CLI and direct ZML PNGs both had SHA-256 `4ff25c07515a45ce2d799b3ec56d9ce2c7e6c53b9575ac174a78c37db798ae98`.

The same 1024 × 1024 Octree request with the losslessly repacked `e4m3_scaled` bundle produced the same PNG bytes through direct ZML and the CLI. The logs verified 312 non-unit weight scales, 494 targets at strength 0.8, and eight CUDA placements per run. The CLI took 429.03 s on the RTX 3090.

### 1024 × 1024 CLI verification

Use the same Schnell checkpoint, CLIP-L and T5 tokenizers, and RTX 3090 CUDA setup as the direct launcher reference in the [zml_lib validation guide](https://github.com/MrMybal/zml_lib/tree/main/libraries/flux1#mesurer-les-résolutions-supérieures). Save this request to `$parameters` in the test directory.

```json
{"prompt":"A red lighthouse by the sea at dawn.","width":1024,"height":1024,"steps":4,"text_tokens":256,"seed":42,"decoder":"vae"}
```

Use separate absolute paths for `$jobs` and `$destination` inside the temporary directory. The export includes the PNG and `logs/worker-stderr.log` with the placement checks performed by the launcher.

```powershell
$result = & .\runtime\python\Scripts\python.exe app\tool.py --data-dir $jobs invoke generate_flux_zml `
    --params-file $parameters --export-dir $destination --timeout 1200 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'ImageStudio generation failed' }
$png = $result.outputs.assets[0].file
$sha = (Get-FileHash -LiteralPath $png -Algorithm SHA256).Hash.ToLowerInvariant()
if ($sha -ne '58af39e060b14a98d66cfa7778103d147a9a541c4937095a060bf3f0577dfb8c') {
    throw "PNG SHA-256 differs from the direct ZML launcher: $sha"
}
$result.outputs.placement
```

## FLUX.1 Canny Dev on ZML CUDA

The CLI and **Advanced operations** expose `generate_flux_canny_zml`. Supply a prompt and a local PNG, JPEG or WebP path in `image`. The job owns a private copy of that input. The runtime resizes the image to the requested output dimensions, extracts Canny edges with OpenCV, then uses the ZML VAE encoder to condition the denoiser. The output is an RGB PNG decoded with the FLUX.1 VAE.

Create a separate runtime JSON with the same fields as Schnell. Set `weights` to the prepared `canny_dev` bundle containing the denoiser, CLIP-L, T5-XXL and both halves of the VAE. The Python used by the ZML launcher requires OpenCV. The tokenizer directory accepts `spiece.model` or `tokenizer.json`. The weights are subject to the FLUX.1 Dev Non-Commercial license. [Build and prepare locally](https://github.com/MrMybal/zml_lib/tree/main/libraries/flux1#flux1-canny-dev)

The request accepts dimensions from 16 to 1024 in multiples of 16, guidance from 0 to 100 and edge thresholds from 0 to 255. The lower threshold must be smaller than the upper threshold. Defaults are guidance 30, thresholds 50 and 200, 50 Euler steps, 512 T5 tokens and a random seed. The job returns the resolved seed and conditioning settings.

The command uses a local client with `filesystemExternal` permission to import the selected input. Save the following request to `$parameters` using your source path.

```json
{"image":"D:/images/structure.png","prompt":"A mountain in front of a golden sun, a lake and a white pier, illustration.","width":384,"height":384,"steps":10,"text_tokens":128,"seed":42}
```

```powershell
$env:IMAGESTUDIO_FLUX_CANNY_ZML_CONFIG = $runtimeConfig
$studioPython = '.\runtime\python\Scripts\python.exe'
$client = & $studioPython -B .\app\tool.py --data-dir $jobs create-client `
    --name 'ImageStudio Canny' --permission filesystemExternal | ConvertFrom-Json
$previousToken = $env:CYTOOLS_TOKEN
try {
    $env:CYTOOLS_TOKEN = $client.token
    & $studioPython -B .\app\tool.py --data-dir $jobs invoke generate_flux_canny_zml `
        --backend zml-cuda --params-file $parameters --export-dir $destination --timeout 1800
} finally {
    $env:CYTOOLS_TOKEN = $previousToken
}
```

The Windows RTX 3090 run at 384 × 384 reproduced the direct launcher PNG in ten steps. Both paths confirmed 15 placements on `iree_cuda`. The PNG SHA-256 was `4f8413fc1dc1148a159c0e29bb1aea1dbaf5525d1ef04d690beb636266c8174e`.

## MCP

Call `op_inspect_backend` first to obtain exact model names, available node types, samplers, schedulers and memory measurements. `op_suggest_models` assembles recipes for recognized families from model filenames and the available loaders. Always select a workflow matching the model architecture. An arbitrary custom model can run through a valid ComfyUI API workflow when its nodes and dependencies are installed.

Outputs are files in the job workspace. `cy_export_job` saves a copy before `cy_finish_task` removes the temporary workspace. Profile, model names, paths and other generation settings can be saved in a generation recipe. Provider credentials are supplied from the current process session, the standard Hugging Face token store or environment variables. Variables for external ComfyUI include `IMAGESTUDIO_COMFY_TOKEN_LOCAL` and `IMAGESTUDIO_COMFY_TOKEN_REMOTE`.

## GitHub updates

Set the application's GitHub repository as `owner/name` in Options. Application releases use a version tag such as `v0.1.1` and a single `CyTools_ImageStudio-app.zip` asset with `app/` as its only root. GitHub must provide a SHA256 digest for the ZIP. The updater verifies the size, digest, manifest identity, version and Python syntax before staging. The launcher swaps the application directory under the runtime lock on restart. The preceding app directory is retained for restoration.

Use this asset format for updates compatible with the installed Core wheel and launcher. Use a fresh installation for incompatible runtime or platform prerequisites. The ComfyUI engine and model downloads have their own versioning. The in-app updater consumes tagged release assets. Source commits are available from the repository.

## Sources

- The ImageStudio application is licensed under [GNU Affero General Public License v3.0](../LICENSE) (AGPL-3.0-only). Copyright (C) 2026 Cyberalien. The [ImageStudio repository](https://github.com/MrMybal/CyTools_ImageStudio) is the project source location.
- [CyToolsCore](https://github.com/MrMybal/CyToolsCore) and [CyMCPSDK](https://github.com/MrMybal/CyMCPSDK)
- [CyUI](https://github.com/MrMybal/CyUI), 1.2.0 at `6ef01cfcdb197f3a89d64618ce5ef8818c704728`
- [ComfyUI server API](https://docs.comfy.org/development/comfyui-server/comms_routes) and [ComfyUI v0.37.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.37.0)
