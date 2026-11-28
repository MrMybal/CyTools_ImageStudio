---
id: installation
title: Installation and models
description: Installation and models · CyTools_ImageStudio
section: Guide
order: 10
previous: overview#getting-started
next: guide-lisez-moi
parent: overview
revision: b28a6710aac70795
---

## Start on Windows {#start}

Install Python 3.11 or later. From the application folder run the PowerShell installer with the native CyToolsCore 0.14.2 Windows wheel, then open the launcher.

~~~powershell
powershell -ExecutionPolicy Bypass -File .\app\Install.ps1 -CoreWheel C:\path\to\cytools_core-0.14.2-py3-none-win_amd64.whl
.\CyTools_ImageStudio.exe
~~~

For Linux x64, run **sh app/install_linux.sh /path/to/the-linux-wheel.whl**, then **sh CyTools_ImageStudio.sh**. The desktop needs a graphical session and OpenGL libraries. The Linux launch is documented and still requires validation.

### Install and update with CyInstaller {#cyinstaller-releases}

Get the Windows setup or the Linux .run/.deb from [GitHub Releases](https://github.com/MrMybal/CyTools_ImageStudio/releases/latest). The complete portable ZIP contains its own updater and runs from a writable folder. Open **Updates** to use that copy’s local CyInstaller engine. It verifies GitHub downloads over HTTPS with SHA-256. The Debian package uses APT and keeps this Tool’s working data in the user’s XDG data directory. Use a separate directory for the first installation when replacing a release published before CyInstaller and keep an external backup of data.

## Choose ComfyUI {#choisir-comfyui}

| Setup | What to configure |
| --- | --- |
| An existing installation | Select its **main.py** and Python interpreter. ImageStudio launches a separate process. |
| Managed by ImageStudio | Select CPU or CUDA and choose **Install / resume ComfyUI**. The installer uses Git, Python, ComfyUI v0.37.0 and private PyTorch. |
| Running server | Enter the base URL. An HTTPS proxy can carry authentication. Images are sent to the selected server. |

Save the choice in **Options → Connections**. A local process managed by the studio starts with the first job.

## Use existing or shared models {#reutiliser-les-modeles-du-pc}

**Options → Model folders** accepts ComfyUI libraries and category folders such as checkpoints, diffusion models, LoRAs and ControlNet. The write library is where requested downloads or trained LoRA weights are placed. Refresh models after saving the settings.

**Models** offers separately downloaded SD, FLUX.1 and Qwen weights with SHA-256 verification, as well as downloads by HTTPS URL. Accept gated terms at the provider first. A Hugging Face token entered in the studio stays in the session.

With CyModelHub installed, the studio registers detected persistent models at startup and can reuse verified matching weights. Open **Options → Installation storage → Shared models** to inspect or refresh the last sync. Remote ComfyUI still uses its own folders.
