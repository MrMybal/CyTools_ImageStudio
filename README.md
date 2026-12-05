# CyTools_ImageStudio

## CyInstaller releases

Windows setup and Linux packages are published in [GitHub Releases](https://github.com/MrMybal/CyTools_ImageStudio/releases/latest). Use the complete portable ZIP for a movable copy. Updates opens the CyInstaller engine belonging to this copy. GitHub mode verifies release assets over HTTPS using SHA-256. Keep a backup of data when adopting a fresh managed copy.

The Windows setup and Linux `.run` suggest a folder named `CyTools_ImageStudio`. For a per-user install, the default is `%LOCALAPPDATA%\Programs\CyTools_ImageStudio` on Windows and `~/.local/opt/CyTools_ImageStudio` on Linux. The installer lets you choose another available directory you can write to. The `.deb` uses paths managed by APT and stores working data in the user's XDG data directory.

If a previous installation occupies the target or you want to move a managed installation, close the app and back up your settings and data outside the program folder. Use that installation's uninstaller, keep your data, then run setup in an available directory and restore the backup. Keep the `_cyinstall/` directory with a portable copy when moving it.

[First steps in the offline manual](app/Documentation/Documentation.html#/en/overview/getting-started). In the application, press **F1** for local help. [AI integration](app/Documentation/DocAI.md).

AI image generation and editing with local or remote ComfyUI, an inpainting canvas, ControlNet, LoRA training, and MCP automation.

[Guide en français](LISEZ-MOI.md) · [Developer documentation](app/README.md) · [Tested capabilities](app/CapabilityCoverage.md)

## Features

- Create images from text, use an image as a starting point, or paint a mask on the CyUI canvas for inpainting.
- Add LoRA adapters and ControlNet inputs. Train a LoRA from captioned images on a compatible ComfyUI engine launched by ImageStudio.
- Restore compressed photos in three stages. Remove JPEG artifacts with SwinIR, enlarge with a super-resolution model such as Real-ESRGAN, then clean up details or sharpen.
- Launch a managed ComfyUI installation, reuse an existing installation, or connect to an HTTP(S) server. Import ComfyUI workflows and adjust their inputs before running them.
- Reference model directories across multiple drives. The download catalog includes Stable Diffusion, FLUX.1, and Qwen Image components. The selected ComfyUI server determines which models and nodes can run.
- Automate model discovery, generation, workflows and LoRA training through the native CyToolsCore MCP service.

## Quick start on Windows x64

Install Python 3.11 or newer and obtain the Windows [CyToolsCore platform wheel](app/README.md#cytoolscore-platform-wheel) for version 0.15.1. From the repository root, run the installer and open the included Windows launcher.

```powershell
powershell -ExecutionPolicy Bypass -File .\app\Install.ps1 -CoreWheel C:\path\to\cytools_core-0.15.1-py3-none-win_amd64.whl
.\CyTools_ImageStudio.exe
```

1. In **Options → Connections**, choose an installed ComfyUI, an existing server, or the managed installation. Git is required to install the managed engine.
2. In **Options → Model folders**, add an existing ComfyUI library or assign a standalone folder to a category such as checkpoints or LoRAs. Select **Save settings**, then **Refresh models** in the top bar. An external server uses its own libraries.
3. In **Studio**, select a task and model. Use **Suggest installed models** to find a matching recipe, or choose the components explicitly.

The repository includes the Windows launcher and application source. The installer creates a private Python environment. Models are supplied through existing libraries or downloads on the **Models** page. The Linux launcher and setup script are documented in the [French guide](LISEZ-MOI.md#installation-sur-une-autre-machine).

## MCP

Open **Options → MCP**, start the local service, and copy its URL into your client. The service shares the desktop's runtime and queue. A standalone stdio MCP entry point is also available.

Clients can call `op_inspect_backend` and `op_suggest_models`, then submit `op_generate`, `op_restore_image`, `op_run_workflow`, or `op_train_lora`. Use `cy_get_job` for progress and `cy_export_job` to keep files before finishing the task.

## Image restoration and Colab

In **Restoration**, open a photo, select the models for the stages you need, then set an output scale or exact size. The bundled ComfyUI node adapts the tile size to free memory on the selected PyTorch device. It can use FP16 or BF16 when available and reduce the tile size after an out-of-memory error. The **Performance** profile in **Options → Memory** keeps models resident on an ImageStudio-launched accelerator when post-job unloading is turned off.

The [Colab notebook](app/ImageStudio_Colab.ipynb) uses the same restoration operation from notebook cells with the NVIDIA GPU assigned to the session. It can use a native Linux x64 CyToolsCore wheel or build one from a matching source checkout. An A100 is available only when assigned by Colab. [Colab GPU availability](https://research.google.com/colaboratory/faq.html)

## Validation

Windows x64 testing covered Qwen Image Edit, Stable Diffusion 1.5 text-to-image and mask inpainting, SD 1.5 LoRA training, an MCP-submitted ComfyUI workflow, and installing and starting a fresh managed CPU engine. See the [feature matrix](app/CapabilityCoverage.md) for test limits, including GPU memory requirements.

## License

ImageStudio is licensed under [AGPL-3.0-only](LICENSE). See [component notices](LICENCES/SOURCES.txt) for the engine, SDKs, UI and model licenses.

## Shared models with CyModelHub

CyToolsCore 0.15.1 registers the application's detected local models with CyModelHub
in the background at startup. The application can read verified compatible weights at
their shared paths. Use Options to inspect or refresh the catalogue, or use
`model_hub_sync_status` and `model_hub_sync` through CLI/MCP. Install CyModelHub separately.

Download reuse requires a matching SHA-256. Configure model storage on the server for remote ComfyUI connections.

[CyEIP local and remote engines](app/Docs/EnginePeer.md).

## MCP discovery

Code Mode and the on-demand documentation index are enabled with CyToolsCore 0.15.1. Use `cy_tools_search` with `view: "documentation"`, `cy_resources_read` for the agent guide, and `cy_tools_execute` to chain operations. Use `--mcp-catalog direct` for clients using the previous tool names.
