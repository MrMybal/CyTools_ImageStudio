---
id: guide-lisez-moi
title: Practical guide
description: Practical guide · CyTools_ImageStudio
section: Guide
order: 20
previous: installation#start
next: troubleshooting#first-check
parent: overview
revision: 94f4b7c428a09ab9
---

## Generate, edit and train {#generer-retoucher-et-entrainer}

- For image-to-image editing with Qwen Image Edit, select **Image to image** and **Suggest installed models**. The recipe requires compatible diffusion, text encoder and VAE weights.
- For inpainting, open a source image, choose the mask task and paint the area to change. Use the wheel to zoom and Space + drag to pan. You can reuse a result as the next source.
- Set the intensity of each LoRA. Add ControlNet with a prepared map or Canny preprocessing.
- In **Workflows**, inspect a ComfyUI JSON or a PNG with workflow metadata. For special widgets or subgraphs, export **Save (API Format)** from ComfyUI. The selected engine must already have the custom nodes.
- In **LoRA training**, supply captioned images. A managed engine uses native training nodes and can resume a compatible LoRA. To train on an external server, submit a supported workflow. Install the produced LoRA in your library when needed.
- Export job files to keep results and metadata. Save settings as a JSON recipe in **Options**.

## Restore a compressed image {#restaurer-une-image-compressee}

Open the source in **Restoration**. Install the needed weights in **Models** and refresh, then apply one or more stages.

| Stage | Example | What to check |
| --- | --- | --- |
| JPEG correction | SwinIR ColorCAR q20 | Fewer compression blocks at the input dimensions. |
| Enlargement | Real-ESRGAN ×4plus | Inspect edges at the requested output size. |
| Cleanup | SwinIR Color Denoise 25 | Inspect colour noise and reduce sharpening if it introduces halos. |

The input and output are RGB. The maximum size is 16,384 pixels per side and 96 megapixels, including intermediate enlargement. With Adaptive restoration, tiles shrink on memory pressure. An external server requires the CyToolsRestoration custom node for Adaptive mode. Standard mode uses the server’s native nodes.

### GPU, large files and Colab {#gpu-gros-fichiers-et-colab}

Choose the device, tile size, overlap, precision and memory budget in the engine and advanced settings. A managed engine can keep weights loaded with **Performance** and post-job unloading disabled. Use the supplied ImageStudio_Colab.ipynb for notebook processing on the session’s assigned GPU.

## Manage memory {#memoire}

Use **Options → Memory** to choose CPU or a VRAM profile, reserve GPU memory, unload weights after jobs or stop a managed engine. Sampling settings provide tiled VAE decoding. **Release memory** sends a request to the selected external server.
