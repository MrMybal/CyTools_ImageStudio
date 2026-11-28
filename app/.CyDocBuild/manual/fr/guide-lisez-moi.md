---
id: guide-lisez-moi
title: Guide pratique
description: Guide pratique · CyTools_ImageStudio
section: Guide
order: 20
previous: installation#start
next: troubleshooting#first-check
parent: overview
sourceRevision: 94f4b7c428a09ab9
---

## Générer, retoucher et entraîner {#generer-retoucher-et-entrainer}

- Pour retoucher avec Qwen Image Edit, sélectionnez **Image vers image**, puis **Suggérer des modèles installés**. La recette nécessite des poids de diffusion, d’encodeur de texte et de VAE compatibles.
- Pour une retouche au masque, ouvrez l’image source, choisissez la tâche de masque et peignez la zone à modifier. La molette zoome et Espace + glisser déplace la vue. Un résultat peut servir de nouvelle source.
- Réglez l’intensité de chaque LoRA. Ajoutez un ControlNet à partir d’une carte préparée ou d’un prétraitement Canny.
- Dans **Workflows**, inspectez un JSON ComfyUI ou un PNG contenant ses métadonnées. Pour les widgets spéciaux et les sous-graphes, exportez avec **Save (API Format)** dans ComfyUI. Le moteur sélectionné doit déjà disposer des nœuds personnalisés.
- Dans **Entraînement LoRA**, fournissez les images et leurs descriptions. Un moteur géré utilise les nœuds natifs et peut reprendre un LoRA compatible. Sur un serveur externe, soumettez un workflow compatible. Installez le LoRA obtenu dans votre bibliothèque si nécessaire.
- Exportez les fichiers du job pour conserver les résultats et leurs métadonnées. Enregistrez les réglages dans une recette JSON depuis **Options**.

## Restaurer une image compressée {#restaurer-une-image-compressee}

Ouvrez la source dans **Restauration**. Installez les poids nécessaires dans **Modèles**, actualisez, puis appliquez une ou plusieurs étapes.

| Étape | Exemple | Point à vérifier |
| --- | --- | --- |
| Correction JPEG | SwinIR ColorCAR q20 | Moins de blocs de compression aux dimensions d’origine. |
| Agrandissement | Real-ESRGAN ×4plus | Examinez les contours à la taille de sortie demandée. |
| Nettoyage | SwinIR Color Denoise 25 | Examinez le bruit de couleur et réduisez la netteté si elle crée des halos. |

L’entrée et la sortie sont en RGB. La taille maximale est de 16 384 pixels par côté et de 96 mégapixels, y compris pendant l’agrandissement intermédiaire. En restauration adaptative, les tuiles rétrécissent en cas de manque de mémoire. Sur un serveur externe, ce mode nécessite le nœud personnalisé CyToolsRestoration. Le mode standard utilise les nœuds natifs du serveur.

### GPU, gros fichiers et Colab {#gpu-gros-fichiers-et-colab}

Choisissez le périphérique, les tuiles, leur recouvrement, la précision et le budget mémoire dans le moteur et les réglages avancés. Un moteur géré peut garder les poids chargés avec **Performance** et le déchargement après traitement désactivé. Le fichier ImageStudio_Colab.ipynb fourni traite les images dans un notebook sur le GPU attribué à la session.

## Gérer la mémoire {#memoire}

Dans **Options → Mémoire**, choisissez le CPU ou un profil VRAM, réservez de la mémoire GPU, déchargez les poids après les traitements ou arrêtez le moteur géré. Les réglages d’échantillonnage proposent un décodage VAE par tuiles. **Libérer la mémoire** envoie une demande au serveur externe sélectionné.
