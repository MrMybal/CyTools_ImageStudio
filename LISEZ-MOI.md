# CyTools_ImageStudio

## Installation et mises à jour CyInstaller

Téléchargez les installateurs et les ZIP portables depuis les [releases GitHub](https://github.com/MrMybal/CyTools_ImageStudio/releases/latest).

Le setup Windows et le fichier Linux `.run` proposent un dossier nommé `CyTools_ImageStudio`. En installation personnelle, le chemin proposé est `%LOCALAPPDATA%\Programs\CyTools_ImageStudio` sous Windows et `~/.local/opt/CyTools_ImageStudio` sous Linux. L’assistant permet de choisir un autre dossier disponible et accessible en écriture. Le paquet `.deb` utilise les chemins gérés par APT et stocke les données de travail dans le dossier XDG de l’utilisateur.

Si une ancienne installation occupe le dossier voulu ou si vous souhaitez déplacer une installation gérée, fermez l’application et sauvegardez vos données et réglages hors du dossier du programme. Utilisez le désinstalleur de cette installation en conservant les données, puis lancez le setup dans un dossier disponible et restaurez la sauvegarde. Conservez le dossier `_cyinstall/` avec sa copie portable quand vous la déplacez.

[Premiers pas dans le manuel hors ligne](app/Documentation/Documentation.html#/fr/overview/getting-started). Dans l’application, appuyez sur **F1** pour ouvrir l’aide locale. [Intégration IA](app/Documentation/DocAI.md).

Studio de génération et de retouche d’images par IA avec ComfyUI local ou distant, canvas d’inpainting, ControlNet, entraînement de LoRA et pilotage MCP.

ImageStudio est distribué sous [GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0-only). Les licences des composants tiers figurent dans [LICENCES](LICENCES/SOURCES.txt).

Sous Windows, ouvrir **CyTools_ImageStudio.exe** une fois les dépendances installées. Le studio utilise CyUI pour l’interface et CyToolsCore 0.14.2 avec CyMCPSDK pour les jobs, la CLI et le service MCP. La procédure pour un nouveau poste figure en bas de cette page.

## Choisir ComfyUI

Dans **Options → Connexions**, choisir le moteur par défaut puis cliquer sur **Enregistrer les réglages**. Le moteur du studio se lance au premier job.

| Moteur | Réglage |
| --- | --- |
| **ComfyUI déjà installé** | Choisir le fichier `main.py` et le Python qui lance cette installation. Le studio démarre un processus séparé avec ses propres dossiers de travail. |
| **Installation ImageStudio** | Choisir CUDA ou CPU et cliquer sur **Installer / reprendre ComfyUI**. Git et Python sont nécessaires. L’installation utilise ComfyUI v0.37.0 et un environnement PyTorch privé. |
| **Serveur local** | Indiquer l’adresse d’une instance en cours, par exemple `http://127.0.0.1:8188`. |
| **Serveur distant** | Indiquer l’URL de base du serveur ComfyUI. Un proxy HTTPS peut fournir l’authentification par jeton. Les images d’entrée sont envoyées au serveur choisi. |

## Réutiliser les modèles du PC

Dans **Options → Dossiers de modèles**, ajouter autant de dossiers que nécessaire. Le type **Bibliothèque de modèles ComfyUI** détecte les catégories sous un dossier `models` ou à la racine sélectionnée. Pour un dossier propre à un autre logiciel, choisir sa catégorie, par exemple `checkpoints`, `diffusion_models`, `loras` ou `controlnet`.

Les moteurs lancés par le studio lisent les modèles à leurs emplacements actuels. La **Bibliothèque d’écriture** reçoit les téléchargements et les LoRA que vous décidez d’y installer. Les serveurs externes exposent leurs propres chemins de recherche. Enregistrer les réglages puis cliquer sur **Actualiser les modèles**.

Pour utiliser Qwen Image Edit, sélectionner **Image vers image**, puis **Suggérer des modèles installés**. La recette nécessite le modèle de diffusion, l’encodeur de texte et le VAE compatibles.

L’application est livrée sans poids. La page **Modèles** propose des fichiers Stable Diffusion, FLUX.1 et Qwen Image vérifiés par SHA256, ainsi qu’un téléchargement par URL HTTPS. Pour les modèles sous accès contrôlé, acceptez d’abord les conditions du fournisseur. Un jeton Hugging Face saisi dans le studio dure le temps de la session.

## Générer, retoucher et entraîner

- Dans **Studio**, choisir la tâche et les composants compatibles. **Suggérer des modèles installés** propose des recettes lorsque les poids nécessaires sont visibles sur le serveur.
- Pour retoucher, ouvrir une image, choisir **Retouche au masque** puis peindre en violet la zone à modifier. La molette zoome et Espace + glisser déplace la vue. Le canvas permet de réutiliser un résultat comme source.
- Ajouter des LoRA avec leur intensité et un ou plusieurs ControlNet avec carte préparée ou prétraitement Canny.
- Dans **Workflows**, ouvrir un export ComfyUI JSON ou un PNG avec métadonnées, analyser les nœuds et renseigner les entrées. Pour les graphes à sous-graphes ou widgets spéciaux, utiliser **Save (API Format)** dans ComfyUI. Les nœuds personnalisés doivent déjà être installés sur le moteur sélectionné.
- Dans **Entraînement LoRA**, sélectionner les images et leurs descriptions. Le studio peut reprendre un LoRA existant et installer les nouveaux poids dans la bibliothèque sur demande. L’entraînement guidé utilise les nœuds natifs d’un ComfyUI lancé par ImageStudio. Sur un serveur externe, soumettre un workflow d’entraînement compatible.
- **Exporter les fichiers du job** conserve les résultats et les métadonnées dans un dossier au choix. Les recettes JSON s’enregistrent dans **Options**, avec sauvegarde automatique facultative.

## Connecter un client IA

Dans **Options → MCP**, démarrer le service puis copier son URL dans le client. Le service utilise le profil local Free de CyToolsCore et partage le moteur de la fenêtre. La découverte MCP donne accès à `op_inspect_backend`, `op_suggest_models`, `op_generate`, `op_restore_image`, `op_run_workflow` et `op_train_lora`. Le client suit les jobs avec `cy_get_job` et exporte les fichiers voulus avant `cy_finish_task`.

Pour utiliser un serveur MCP stdio autonome, fermer la fenêtre ou utiliser son URL MCP. Depuis le dossier de l’application, la commande stdio est la suivante.

```powershell
.\runtime\python\Scripts\python.exe .\app\tool.py mcp
```

## Restaurer une image compressée

Dans **Modèles**, le catalogue propose trois poids installables séparément. Dans **Restauration**, ouvrir l’image et choisir les étapes à appliquer.

| Étape | Modèle du catalogue | Effet |
| --- | --- | --- |
| Correction JPEG | SwinIR ColorCAR q20 | Corrige les artefacts de compression en gardant les dimensions. |
| Super-résolution | Real-ESRGAN ×4plus | Calcule les détails à sa résolution native. Le studio ajuste ensuite les dimensions au facteur ou à la taille demandée. |
| Amélioration | SwinIR Color Denoise 25 | Atténue le bruit de couleur à la taille de sortie. Le réglage de netteté est facultatif. |

Après téléchargement, **Actualiser les modèles** puis **Utiliser les modèles recommandés installés** renseigne les sélecteurs avec les poids visibles. Les modèles personnels compatibles se placent dans une bibliothèque `upscale_models`. Les étapes de correction et d’amélioration utilisent des modèles natifs 1×. Le traitement travaille en RGB. L’interface affiche les dimensions prévues et les dimensions du résultat. La taille est limitée à 16 384 pixels par côté et 96 mégapixels. Avec un modèle ×4, sa sortie intermédiaire doit également tenir dans cette limite. [Poids SwinIR](https://github.com/JingyunLiang/SwinIR/releases/tag/v0.0) · [Poids Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.1.0)

### GPU, gros fichiers et Colab

Le moteur adaptatif utilise le périphérique choisi par ComfyUI. Les tuiles s’ajustent à la mémoire disponible et rétrécissent en cas de saturation. Une carte avec davantage de mémoire peut traiter une plus grande zone par passe. Les réglages avancés permettent de fixer la taille des tuiles, leur recouvrement, le budget mémoire, la précision et l’emplacement des images intermédiaires. Pour traiter plusieurs images de suite sur un moteur géré, le profil **Performance** permet de réutiliser les poids en VRAM lorsque **Décharger les poids après chaque job** est décoché.

Sur un serveur ComfyUI externe, le mode **Standard** utilise les nœuds natifs du serveur. Le mode **Adaptatif** demande le dossier `app/comfy_nodes/CyToolsRestoration` dans ses nœuds personnalisés et un redémarrage. La carte et les pilotes dépendent alors de ce serveur. Les installations ComfyUI existantes peuvent utiliser les piles compatibles de PyTorch, notamment CUDA, ROCm ou Intel XPU. DirectML est sélectionnable pour une installation existante qui le fournit.

Le [notebook Colab](app/ImageStudio_Colab.ipynb) lance le moteur et l’opération ImageStudio dans le runtime GPU Colab. Il conserve le moteur entre les images et affiche la carte attribuée. L’attribution d’une A100 et sa mémoire dépendent de la session. Le notebook fonctionne par cellules avec un moteur sur la boucle locale. [FAQ Colab](https://research.google.com/colaboratory/faq.html)

## Mémoire

Pour les moteurs lancés par le studio, **Options** propose le calcul CPU, plusieurs profils VRAM, une réserve GPU, le déchargement après chaque job et l’arrêt complet du moteur. Le décodage VAE par tuiles se règle dans **Échantillonnage**. **Libérer la mémoire** sur un serveur externe envoie une demande au serveur sélectionné.

## Installation sur une autre machine

Sur Windows x64, installer Python 3.11 ou supérieur et récupérer le [wheel natif Windows de CyToolsCore 0.14.2](app/README.md#cytoolscore-platform-wheel). Depuis la racine du dépôt, lancer les commandes suivantes.

```powershell
powershell -ExecutionPolicy Bypass -File .\app\Install.ps1 -CoreWheel C:\chemin\vers\cytools_core-0.14.2-py3-none-win_amd64.whl
.\CyTools_ImageStudio.exe
```

Pour Linux x64, utiliser `sh app/install_linux.sh /chemin/vers/le-wheel-linux.whl`, puis `sh CyTools_ImageStudio.sh`. Linux demande un environnement graphique et les bibliothèques OpenGL requises par Dear ImGui. Le lancement Linux reste à valider.

[Couverture et vérifications](app/CapabilityCoverage.md) · [Installation développeur](app/README.md)

## Modèles partagés avec CyModelHub

Installez [CyModelHub](https://github.com/MrMybal/CyModelHub) séparément pour partager
les modèles sur cet ordinateur. Au démarrage, l’application enregistre les modèles
persistants qu’elle détecte. Un modèle compatible et vérifié peut être utilisé à son
emplacement actuel. Ouvrez **Options → Stockage des installations → Modèles partagés** pour consulter la dernière
synchronisation, voir les erreurs ou actualiser le catalogue. Les modèles existants
restent utilisables si le Hub est indisponible.

Dans la CLI ou via MCP, utilisez `model_hub_sync_status` pour consulter le résultat,
`model_hub_sync` pour actualiser et `model_hub_check` pour vérifier la disponibilité
et l’intégrité d’un modèle.

La réutilisation des fichiers téléchargés exige un SHA-256 correspondant. Pour une connexion ComfyUI distante, configurez les modèles sur le serveur.

[Moteurs locaux et distants CyEIP](app/Docs/EnginePeer.fr.md).
