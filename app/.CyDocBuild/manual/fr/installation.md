---
id: installation
title: Installation et modèles
description: Installation et modèles · CyTools_ImageStudio
section: Guide
order: 10
previous: overview#getting-started
next: guide-lisez-moi
parent: overview
sourceRevision: b28a6710aac70795
---

## Démarrer sous Windows {#start}

Installez Python 3.11 ou ultérieur. Depuis le dossier de l’application, exécutez l’installateur PowerShell avec le wheel natif Windows de CyToolsCore 0.14.2, puis ouvrez le lanceur.

~~~powershell
powershell -ExecutionPolicy Bypass -File .\app\Install.ps1 -CoreWheel C:\chemin\vers\cytools_core-0.14.2-py3-none-win_amd64.whl
.\CyTools_ImageStudio.exe
~~~

Sous Linux x64, exécutez **sh app/install_linux.sh /chemin/vers/le-wheel-linux.whl**, puis **sh CyTools_ImageStudio.sh**. L’interface demande une session graphique et les bibliothèques OpenGL. Le lancement Linux est documenté et reste à valider.

### Installer et mettre à jour avec CyInstaller {#cyinstaller-releases}

Les installateurs Windows et Linux .run/.deb sont disponibles via [les releases GitHub](https://github.com/MrMybal/CyTools_ImageStudio/releases/latest). Le ZIP portable complet contient son moteur de mise à jour et fonctionne dans un dossier accessible en écriture. Ouvrez **Mises à jour** pour utiliser CyInstaller dans cette copie. Le moteur vérifie les téléchargements GitHub en HTTPS avec SHA-256. Le paquet Debian passe par APT et stocke les données de travail dans le dossier XDG de l’utilisateur. Pour le premier passage à CyInstaller, utilisez un dossier distinct et conservez une sauvegarde externe des données.

## Choisir ComfyUI {#choisir-comfyui}

| Solution | Réglage |
| --- | --- |
| Installation existante | Sélectionnez son fichier **main.py** et son interpréteur Python. ImageStudio démarre un processus séparé. |
| Installation gérée par ImageStudio | Choisissez CPU ou CUDA, puis **Installer / reprendre ComfyUI**. L’installateur utilise Git, Python, ComfyUI v0.37.0 et un PyTorch privé. |
| Serveur en cours d’exécution | Indiquez l’URL de base. Un proxy HTTPS peut fournir une authentification. Les images sont envoyées au serveur choisi. |

Enregistrez dans **Options → Connexions**. Un processus local géré par le studio démarre au premier traitement.

## Réutiliser les modèles locaux et partagés {#reutiliser-les-modeles-du-pc}

**Options → Dossiers de modèles** accepte les bibliothèques ComfyUI et les dossiers d’une catégorie comme les checkpoints, les modèles de diffusion, les LoRA ou les ControlNet. La bibliothèque d’écriture reçoit les téléchargements demandés et les poids LoRA entraînés. Actualisez les modèles après avoir enregistré les réglages.

**Modèles** propose des poids SD, FLUX.1 et Qwen téléchargés séparément avec vérification SHA-256, ainsi que le téléchargement par URL HTTPS. Pour un modèle sous accès contrôlé, acceptez d’abord les conditions du fournisseur. Un jeton Hugging Face saisi dans le studio reste dans la session.

Si CyModelHub est installé, le studio enregistre au démarrage les modèles persistants détectés et peut réutiliser les poids vérifiés correspondants. Ouvrez **Options → Stockage des installations → Modèles partagés** pour consulter ou actualiser la synchronisation. ComfyUI distant utilise ses propres dossiers.
