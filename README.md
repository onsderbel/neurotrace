# NeuroTrace

Détection de tumeurs cérébrales sur IRM par IA, avec traçabilité et vérification d'intégrité des résultats sur
Hyperledger Fabric. Prototype pédagogique (mini-projet blockchain, année universitaire 2026-2027).

> **Prototype pédagogique, pas un diagnostic.** Ce logiciel n'est pas un outil médical.

L'IA joue le médecin, la blockchain joue le notaire : la blockchain ne stocke que des **empreintes SHA-256 et des
métadonnées**, jamais d'image. Chaque étape produit un fichier rangé hors chaîne (`storage/cases/CASE_xxx/`) dont
l'empreinte est enregistrée sur Fabric ; si un fichier est modifié après coup, la vérification affiche
`MODIFICATION_DETECTED`.

## Pipeline

    Image IRM → Prétraitement → IA (ResNet18) → Grad-CAM → Validation → SHA-256 → Hyperledger Fabric → Vérification

    Navigateur ──► API FastAPI (backend/, port 8000) ──► Orchestrateur (orchestrator/)
                                                           ├─ PreprocessingAgent  (ai/preprocessing.py)
                                                           ├─ InferenceAgent      (ai/inference.py, ai/explainability.py)
                                                           ├─ ValidationAgent     (ai/validation.py)
                                                           └─ TraceabilityAgent   (traceability/)
                                                                   │ ArtifactRecorder + verify_case
                                                                   ▼
                                                 Gateway Node.js (127.0.0.1:3000, clé API)
                                                                   ▼
                                                 Hyperledger Fabric (mychannel, chaincode neurotrace)

Chaîne de provenance enregistrée pour chaque cas (chaque artefact référence le précédent) :

| Type d'artefact | Fichier | Contenu |
|---|---|---|
| `ORIGINAL_IMAGE` | `original.png` | image reçue, convertie en PNG |
| `PREPROCESSED_IMAGE` | `preprocessed.png` | image 224×224 donnée au modèle |
| `FEATURES` | `features.json` | résumé du prétraitement (qualité, étapes, paramètres) |
| `PREDICTION` | `prediction.json` | classe, scores, confiance, modèle |
| `VALIDATION` | `validation.json` | statut, raisons, contrôles, seuils |
| `EXPLANATION` | `gradcam.png` | carte Grad-CAM |
| `FINAL_RESULT` | `final_result.json` | décision finale + journal des agents |

Formats exacts : [`docs/CONTRAT_DONNEES.md`](docs/CONTRAT_DONNEES.md).

## Structure du dépôt

| Dossier | Contenu |
|---|---|
| `ai/` | Prétraitement, inférence, Grad-CAM, validation, notebook d'entraînement, résultats (`ai/results/`) |
| `orchestrator/` | Agents spécialisés, orchestrateur, journal des actions |
| `backend/` | API FastAPI : upload, `case_id`, conversion PNG, résultat, historique, vérification, interface |
| `frontend/` | Interface web (une seule page HTML/CSS/JavaScript, sans compilation) |
| `traceability/` | SHA-256, stockage hors chaîne, enregistrement des artefacts, vérification d'intégrité |
| `blockchain/` | Chaincode JavaScript, gateway Node.js, scripts du réseau Fabric ([`blockchain/README.md`](blockchain/README.md)) |
| `scripts/` | Vérification de l'environnement, simulation du pipeline, démonstration de fraude |
| `docs/` | Contrat de données, scénario de démonstration |
| `storage/cases/` | Stockage hors chaîne (non versionné) |

## Installation (une seule fois)

Testé sous **WSL 2 (Ubuntu 24.04)** avec Python 3.12, Node.js 22, Docker, Hyperledger Fabric 2.5.16 et CA 1.5.17.

1. Prérequis système : Docker, Node.js 18+, Python 3.12 avec `python3.12-venv`, `jq`, et Fabric installé dans
   `~/fabric-samples` (binaires et images Docker). Vérification :

        bash scripts/check_env.sh

   (Go n'est pas nécessaire : le chaincode est en JavaScript.)

2. Environnement Python (PyTorch en version CPU, versions figées) :

        python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt

3. Gateway et clé API (la clé reste dans le dossier personnel, jamais dans Git) :

        (cd blockchain/gateway && npm ci) && openssl rand -hex 16 > ~/.neurotrace_key && chmod 600 ~/.neurotrace_key

4. Modèle entraîné : copier `neurotrace_model.pt` (45 Mo, non versionné, transmis à part) dans `ai/models/`.
   Son entraînement est reproductible avec `ai/notebooks/` (Google Colab).

## Lancement

Trois terminaux, depuis la racine du dépôt :

1. Réseau Fabric neuf + déploiement et test du chaincode (attendu : `12 OK, 0 KO`) :

        bash blockchain/scripts/reset_all.sh

   Le registre étant vide après ce script, vider aussi le stockage hors chaîne (supprime tous les cas sur le disque) :

        find storage/cases -mindepth 1 -maxdepth 1 -name 'CASE_*' -exec rm -rf {} +

2. Gateway :

        cd blockchain/gateway && GATEWAY_API_KEY=$(cat ~/.neurotrace_key) node server.js

3. API + interface (charge le modèle au démarrage) :

        source .venv/bin/activate && GATEWAY_API_KEY=$(cat ~/.neurotrace_key) python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

Ouvrir **http://localhost:8000**. Documentation de l'API : http://localhost:8000/docs.

Modes sans Fabric (développement, ou plan B) :

- `NEUROTRACE_SIM=1` : blockchain simulée en mémoire, stockage temporaire (rien n'est conservé), vrai modèle.
- `NEUROTRACE_ORCHESTRATOR=stub` : orchestrateur simulé (données synthétiques, sans modèle).

## Tests

    source .venv/bin/activate && GATEWAY_API_KEY=$(cat ~/.neurotrace_key) pytest

La clé est nécessaire quand le gateway est lancé : le test d'intégration l'appelle vraiment, et sans clé le gateway
répond `401` (ce test échoue alors, c'est la protection qui fonctionne). Gateway arrêté : ce test est sauté.

- `ai/`, `traceability/`, `backend/`, `orchestrator/` : 140 tests (le test du vrai gateway est sauté si le gateway n'est pas lancé ;
  le test du vrai modèle est sauté si `neurotrace_model.pt` est absent).
- Chaincode sur le réseau Fabric : `bash blockchain/scripts/test_chaincode.sh` (lancé par `reset_all.sh`).
- Démonstration de fraude en ligne de commande (gateway lancé) : `python scripts/fraud_demo.py`.

Tests minimums du sujet, couverts par `orchestrator/tests/test_orchestrator.py` : image valide, intégrité d'un
artefact intact, modification détectée, image invalide sans plantage, confiance faible → « Révision requise ».

## Démonstration

Scénario complet, à répéter : [`docs/SCENARIO_DEMO.md`](docs/SCENARIO_DEMO.md) (cas accepté, révision requise,
image invalide, fraude détectée).

## Résultats et limites (résumé)

- Modèle : ResNet18 pré-entraîné (transfer learning), 4 classes (`glioma`, `meningioma`, `notumor`, `pituitary`),
  dataset Kaggle *Brain Tumor MRI*. Sur 1600 images de test : **accuracy 94,75 %**, F1 macro 0,946 ;
  le gliome est le moins bien reconnu (rappel 0,82).
- Système complet (prétraitement + IA + Grad-CAM + validation 1.1.0), mesuré par `scripts/evaluate_pipeline.py`
  (détail image par image : `ai/results/pipeline_evaluation.csv`). Sur les 1600 images de test : **86,5 % acceptés**
  automatiquement avec une **précision de 99,28 %** (10 erreurs acceptées), 12,4 % en révision, 1,1 % rejetés ;
  **88 % des erreurs du modèle sont interceptées** (74 sur 84). Règles choisies sur le groupe validation (840 images) ;
  la règle renforcée « pas de tumeur » a été décidée après avoir vu des statistiques du test : chiffres indicatifs.
- La blockchain prouve l'**intégrité** des fichiers, pas l'exactitude médicale du résultat.
- Grad-CAM est une aide visuelle floue (grille 7×7), pas une segmentation.
- Les images « pas de tumeur » du dataset viennent d'une autre source : le modèle peut apprendre le style de l'image.

## Règles

- Jamais dans Git : images IRM, modèles `.pt`, clés (`~/.neurotrace_key`), `storage/cases/*`, `.venv`.
- Aucun nom de patient ni nom de fichier d'origine n'est enregistré ; les cas sont identifiés par `CASE_001`, `CASE_002`…
