---
id: overview
title: CyTools_ImageStudio
description: Generate and edit images with a local or remote ComfyUI engine. Start from text, a source image or a painted mask, then inspect, reuse or export the result.
section: Guide
order: 0
previous:
next: installation#start
revision: 1aaf9b40b925f377
---

Generate and edit images with a local or remote ComfyUI engine. Start from text, a source image or a painted mask, then inspect, reuse or export the result.

## Getting started {#getting-started}

```steps
{"items": [{"title": "Connect an engine", "body": "In **Options → Connections**, choose a running ComfyUI server or a managed installation. Save the settings.", "result": "The selected backend is displayed.", "troubleshooting": "For a managed installation, check Git, Python and the private engine status."}, {"title": "Choose a model", "body": "In **Options → Model folders**, add an existing library for a locally managed engine. Refresh models, then use **Suggest installed models** in **Studio**.", "result": "The studio proposes recipes whose components are visible to the selected server.", "troubleshooting": "If the server is external, add the files to its model directories and refresh again."}, {"title": "Generate a first image", "body": "Select text-to-image, choose a compatible recipe, enter a short prompt and run the job.", "result": "A completed image can be opened as a new source or exported.", "troubleshooting": ""}]}
```

```diagram
{"type": "flow", "title": "First workflow", "description": "See what comes before the first result.", "nodes": [{"id": "step-1", "label": "Connect an engine", "x": 0, "y": 0}, {"id": "step-2", "label": "Choose a model", "x": 285, "y": 0}, {"id": "step-3", "label": "Generate a first image", "x": 570, "y": 0}], "edges": [{"from": "step-1", "to": "step-2"}, {"from": "step-2", "to": "step-3"}]}
```

## Choose a topic {#topics}

- [Installation and models](doc:installation)
- [Practical guide](doc:guide-lisez-moi)
- [Troubleshooting](doc:troubleshooting)
- [Automation and API](doc:operations)
