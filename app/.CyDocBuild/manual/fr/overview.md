---
id: overview
title: CyTools_ImageStudio
description: Générez et retouchez des images avec un moteur ComfyUI local ou distant. Partez d’un texte, d’une image ou d’un masque peint, puis contrôlez, réutilisez ou exportez le résultat.
section: Guide
order: 0
previous:
next: installation#start
sourceRevision: 1aaf9b40b925f377
---

Générez et retouchez des images avec un moteur ComfyUI local ou distant. Partez d’un texte, d’une image ou d’un masque peint, puis contrôlez, réutilisez ou exportez le résultat.

## Premiers pas {#getting-started}

```steps
{"items": [{"title": "Connecter un moteur", "body": "Dans **Options → Connexions**, choisissez un serveur ComfyUI actif ou une installation gérée. Enregistrez les réglages.", "result": "Le moteur sélectionné est affiché.", "troubleshooting": "Pour une installation gérée, vérifiez Git, Python et l’état du moteur privé."}, {"title": "Choisir un modèle", "body": "Dans **Options → Dossiers de modèles**, ajoutez une bibliothèque existante pour un moteur géré localement. Actualisez les modèles, puis utilisez **Suggérer des modèles installés** dans **Studio**.", "result": "Le studio propose des recettes dont les composants sont visibles sur le serveur choisi.", "troubleshooting": "Sur un serveur externe, ajoutez les fichiers à ses dossiers de modèles puis actualisez."}, {"title": "Générer une première image", "body": "Choisissez texte vers image, sélectionnez une recette compatible, saisissez une courte description et lancez le traitement.", "result": "Vous pouvez ouvrir l’image obtenue comme nouvelle source ou l’exporter.", "troubleshooting": ""}]}
```

```diagram
{"type": "flow", "title": "Premier parcours", "description": "Visualisez les étapes qui précèdent le premier résultat.", "nodes": [{"id": "step-1", "label": "Connecter un moteur", "x": 0, "y": 0}, {"id": "step-2", "label": "Choisir un modèle", "x": 285, "y": 0}, {"id": "step-3", "label": "Générer une première image", "x": 570, "y": 0}], "edges": [{"from": "step-1", "to": "step-2"}, {"from": "step-2", "to": "step-3"}]}
```

## Choisir une rubrique {#topics}

- [Installation et modèles](doc:installation)
- [Guide pratique](doc:guide-lisez-moi)
- [Dépannage](doc:troubleshooting)
- [Automatisation et API](doc:operations)
