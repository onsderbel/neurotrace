Détection de tumeurs cérébrales par IA + traçabilité et intégrité via Hyperledger Fabric. Prototype pédagogique, année universitaire 2026-2027.

## Structure

| Dossier | Contenu | Responsable |
|---|---|---|
| `ai/` | Entraînement, prétraitement, validation, Grad-CAM | B |
| `orchestrator/` | Agents (prétraitement, IA + Grad-CAM, validation, traçabilité) et orchestrateur | B |
| `blockchain/` | Réseau Fabric, chaincode, gateway HTTP | A |
| `backend/` | API FastAPI : upload, `case_id`, conversion PNG, résultat, historique, vérification | A |
| `traceability/` | SHA-256, stockage hors chaîne, enregistrement des artefacts, vérification d'intégrité | A |
| `frontend/` | Interface web | B |
| `storage/` | Stockage hors chaîne (non versionné) | A |
| `docs/` | Contrat de données, rapport | Les deux |
| `scripts/` | Scripts utilitaires (check_env.sh), démonstrations (fraude, simulation) | A |

## Pipeline

Image IRM -> Prétraitement -> IA -> Validation -> Explication -> SHA-256 -> Fabric -> Vérification

Chaîne de provenance enregistrée sur Fabric (chaque artefact référence le précédent) :

| Type d'artefact | Fichier | `artifact_id` |
|---|---|---|
| `ORIGINAL_IMAGE` | `original.png` | `ART_CASE_001_original` |
| `PREPROCESSED_IMAGE` | `preprocessed.png` | `ART_CASE_001_preprocessed` |
| `FEATURES` | `features.json` | `ART_CASE_001_features` |
| `PREDICTION` | `prediction.json` | `ART_CASE_001_prediction` |
| `VALIDATION` | `validation.json` | `ART_CASE_001_validation` |
| `EXPLANATION` | `gradcam.png` | `ART_CASE_001_explanation` |
| `FINAL_RESULT` | `final_result.json` | `ART_CASE_001_final` |

En cas d'arrêt précoce (image inutilisable, par exemple une image uniforme), la chaîne est plus courte : `ORIGINAL_IMAGE` puis `FINAL_RESULT`, avec un parent explicite.

## État d'avancement

**Partie A (blockchain, traçabilité, API) : terminée, testée de bout en bout sur Fabric.**
Chaincode (Org1 écrit, Org2 lit seulement), gateway HTTP protégé par clé API, `ArtifactRecorder`, `verify_case`, scénario de fraude, API FastAPI.

**Partie B (IA, agents, orchestrateur) : intégrée** (PR #6). L'API appelle l'orchestrateur réel avec le modèle `resnet18_brain_mri`.

**Interface web : à réaliser par B** (`frontend/`). Voir « Pour l'interface web » ci-dessous.

## Installation

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    (cd blockchain/gateway && npm install)
    openssl rand -hex 16 > ~/.neurotrace_key && chmod 600 ~/.neurotrace_key

Le modèle `neurotrace_model.pt` n'est pas dans Git (règle ci-dessous) : il est transmis à part et se place dans `ai/models/neurotrace_model.pt`. Sans lui, l'API refuse de démarrer avec un message explicite.

## Démarrage

1. Réseau Fabric, chaincode et tests du chaincode (attendu : `11 OK, 0 KO`) :

        bash blockchain/scripts/reset_all.sh

2. Gateway, dans un terminal à part (à relancer après chaque `reset_all.sh`) :

        cd blockchain/gateway
        export GATEWAY_API_KEY="$(cat ~/.neurotrace_key)"
        node server.js

3. API, dans un autre terminal, depuis la racine du dépôt :

        source .venv/bin/activate
        export GATEWAY_API_KEY="$(cat ~/.neurotrace_key)"
        python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

Variables d'environnement :

| Variable | Rôle |
|---|---|
| `GATEWAY_API_KEY` | Clé partagée entre le gateway et le client Python (obligatoire si le gateway la définit) |
| `NEUROTRACE_ORCHESTRATOR=stub` | Orchestrateur simulé, sans modèle (données synthétiques `simulated: true`) |
| `NEUROTRACE_SIM=1` | Mode sans Fabric : client en mémoire, stockage temporaire |
| `NEUROTRACE_MODEL` | Chemin du modèle (par défaut `ai/models/neurotrace_model.pt`) |
| `NEUROTRACE_CORS_ORIGINS` | Origines autorisées pour l'interface web, séparées par des virgules (désactivé par défaut) |

## API

| Méthode | Route | Rôle |
|---|---|---|
| POST | `/cases` | Upload d'une image JPEG ou PNG (champ `file`, 10 Mo maximum), génération du `case_id`, conversion PNG, pipeline complet |
| GET | `/cases/{id}` | Résultat du cas (`final_result.json`) |
| GET | `/cases/{id}/history` | Historique blockchain du cas, dans l'ordre de la chaîne |
| POST | `/cases/{id}/verify` | Recalcule le SHA-256 de chaque fichier du cas et le compare à la blockchain |
| GET | `/health` | État de l'API |

Documentation interactive : `http://127.0.0.1:8000/docs`.

## Pour l'interface web (B)

**Durée.** `POST /cases` est synchrone : environ 2 secondes par bloc Fabric, soit une quinzaine de secondes pour un cas complet à 7 artefacts, et environ 4 secondes pour un arrêt précoce. L'interface doit afficher une progression et ne pas fixer de délai court.

**Réponse de `POST /cases` et de `GET /cases/{id}`** : `{"case_id": "CASE_001", "result": {...}}`. Champs de `result` : `status` (`ACCEPTED`, `REVIEW_REQUIRED`, `REJECTED`, `ERROR`), `status_label` (libellé français), `predicted_class`, `confidence`, `class_scores`, `model_id`, `model_version`, `reasons`, `stopped_at`, `error`, `explanation`, `journal` (actions des agents), `disclaimer`. En arrêt précoce, `predicted_class` et `confidence` valent `null`.

**Erreurs** (`detail` est un texte, sauf pour le 502 en cours de pipeline qui renvoie `{"case_id", "error"}`) :

| Code | Cause |
|---|---|
| 400 | Fichier illisible, ou format autre que JPEG et PNG |
| 413 | Fichier de plus de 10 Mo |
| 422 | Identifiant de cas mal formé (attendu `CASE_` suivi de 3 chiffres ou plus) |
| 404 | Cas ou historique inconnu |
| 502 | Blockchain indisponible ou enregistrement interrompu |

**Vérification d'intégrité.** `POST /cases/{id}/verify` renvoie `status` (`INTEGRITY_VERIFIED` ou `MODIFICATION_DETECTED`) et la liste des artefacts avec `expected_sha256`, `actual_sha256` et `reason` (`HASH_MISMATCH` ou `FILE_MISSING`).

**CORS.** Si l'interface n'est pas servie par l'API, lancer celle-ci avec l'origine de l'interface, par exemple :

    NEUROTRACE_CORS_ORIGINS=http://localhost:5173 python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

## Tests et démonstrations

    python -m pytest backend traceability -q      # gateway et clé API nécessaires pour ne rien ignorer
    python scripts/simulate_pipeline.py --real    # cas simulé sur Fabric
    python scripts/fraud_demo.py                  # scénario de fraude

Démonstration de fraude à travers l'API : après un `POST /cases`, ajouter un octet à `storage/cases/CASE_001/prediction.json`, puis `POST /cases/CASE_001/verify` répond `MODIFICATION_DETECTED` et désigne `PREDICTION`. La partie blockchain est détaillée dans `blockchain/README.md`.

## Règles Git

- Une branche par fonctionnalité : `feat/chaincode`, `feat/ia-training`...
- Pas de commit direct sur `main` : Pull Request puis relecture par l'autre
- Jamais d'images IRM, de modèles lourds ou de clés dans Git
