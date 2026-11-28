---
id: operations
title: Automation and API
description: Automation and API · CyTools_ImageStudio
section: Reference
order: 80
previous: guide-lisez-moi
next:
parent: overview
revision: 1e54bb8709b4cb49
---

## Connect a local client {#mcp}

**Options → MCP** opens the local service controls. Connect a client to the displayed URL, use the operation catalogue, then follow the job and export any files you want to retain. Typical tasks use **inspect_backend**, **suggest_models**, **generate**, **restore_image**, **run_workflow** or **train_lora**.

## Inspect the contract {#cli}

Use the bundled Python interpreter to inspect the active schema.

~~~powershell
.\runtime\python\Scripts\python.exe .\app\tool.py describe
~~~
