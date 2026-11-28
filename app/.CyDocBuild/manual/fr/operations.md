---
id: operations
title: Automatisation et API
description: Automatisation et API · CyTools_ImageStudio
section: Référence
order: 80
previous: guide-lisez-moi
next:
parent: overview
sourceRevision: 1e54bb8709b4cb49
---

## Connecter un client local {#mcp}

Les commandes du service local se trouvent dans **Options → MCP**. Connectez un client à l’URL affichée, consultez le catalogue, puis suivez le traitement et exportez les fichiers à conserver. Parmi les opérations disponibles figurent **inspect_backend**, **suggest_models**, **generate**, **restore_image**, **run_workflow** et **train_lora**.

## Consulter le contrat {#cli}

Utilisez l’interpréteur Python privé pour consulter le schéma actif.

~~~powershell
.\runtime\python\Scripts\python.exe .\app\tool.py describe
~~~
