Détection de tumeurs cérébrales par IA + traçabilité et intégrité via Hyperledger Fabric. Prototype pédagogique, année universitaire 2026-2027.

## Structure

| Dossier | Contenu | Responsable |
|---|---|---|
| `ai/` | Entraînement, prétraitement, validation, Grad-CAM | B |
| agents et orchestrateur | `Orchestrator.run(case_id, png_bytes)` (emplacement : à compléter par B) | B |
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

## État d'avancement

### Partie A (blockchain, traçabilité, API) : terminée, testée

- Réseau Hyperledger Fabric de test (`mychannel`, 2 organisations) et chaincode `neurotrace` : enregistrement sans écrasement, historique d'un cas, vérification d'un hash, Org1 écrit et Org2 lit seulement (`bash blockchain/scripts/test_chaincode.sh` : 11 OK).
- Gateway HTTP Node.js (`127.0.0.1:3000`, clé API) et client Python `BlockchainClient`.
- `ArtifactRecorder` : un seul appel par étape (rangement hors chaîne, SHA-256, enregistrement sur Fabric), rejouable sans risque après une panne.
- `verify_case` et scénario de fraude (`python scripts/fraud_demo.py`) : `INTEGRITY_VERIFIED`, puis `MODIFICATION_DETECTED`, puis `INTEGRITY_VERIFIED`.
- API FastAPI (`backend/`) : upload, génération du `case_id`, conversion PNG, résultat, historique, vérification.
- Tests : `python -m pytest backend traceability -q`.
- Orchestrateur **simulé** (`backend/pipeline.py`) en attendant celui de B, avec la même interface.

### Partie B (IA, agents, orchestrateur) : à compléter par B

- À brancher : `Orchestrator.run(case_id, png_bytes)`, voir « Brancher l'orchestrateur » ci-dessous.

## Brancher l'orchestrateur (pour B)

L'API appelle `orchestrator.run(case_id, png_bytes) -> dict`. `png_bytes` est l'image déjà convertie en PNG, `case_id` est de la forme `CASE_001`. Pour enregistrer chaque étape :

```python
from traceability.recorder import ArtifactRecorder
from traceability.blockchain_client import BlockchainClient
from traceability.fake_client import FakeBlockchainClient   # développement sans Fabric
from traceability.verify import verify_case

rec = ArtifactRecorder(BlockchainClient())    # ou ArtifactRecorder(FakeBlockchainClient())
rec.record(case_id, "PREDICTION", prediction_bytes, model_version="1.0.0")
verify_case(case_id)                          # INTEGRITY_VERIFIED ou MODIFICATION_DETECTED
```

- Le parent de chaque artefact est celui de la chaîne ci-dessus. Pour un arrêt précoce (image invalide, rejet), passer un `parent_artifact_id` explicite à `FINAL_RESULT`, sinon le chaincode refuse le parent par défaut.
- `record` est idempotent : rappeler avec les mêmes octets ne crée pas de doublon. Il lève `BlockchainError` si Fabric est indisponible.
- Le chaincode pose lui-même le `timestamp` : ne pas s'y fier côté appelant.
- Un seul point à modifier côté API : `build_orchestrator()` dans `backend/pipeline.py`. Elle est appelée une seule fois au démarrage, c'est donc aussi là que se charge le modèle (`load_model()`).

## API

Lancement, depuis la racine du dépôt :

    python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

Variable `NEUROTRACE_SIM=1` : mode sans Fabric (client en mémoire, stockage temporaire). Sinon : réseau Fabric et gateway lancés, voir `blockchain/README.md`.

| Méthode | Route | Rôle |
|---|---|---|
| POST | `/cases` | Upload d'une image (champ `file`), génération du `case_id`, conversion PNG, pipeline |
| GET | `/cases/{id}` | Résultat du cas (`final_result.json`) |
| GET | `/cases/{id}/history` | Historique blockchain du cas |
| POST | `/cases/{id}/verify` | Vérifie l'intégrité de tous les fichiers du cas |

Documentation interactive : `http://127.0.0.1:8000/docs`.

## Démarrage

- `bash scripts/check_env.sh` : vérifie l'environnement
- Lire `docs/CONTRAT_DONNEES.md` avant de coder un module
- Partie blockchain, gateway et tests : `blockchain/README.md`

## Règles Git

- Une branche par fonctionnalité : `feat/chaincode`, `feat/ia-training`...
- Pas de commit direct sur `main` : Pull Request puis relecture par l'autre
- Jamais d'images IRM, de modèles lourds ou de clés dans Git
