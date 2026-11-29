# Partie Blockchain : NeuroTrace

La blockchain ne stocke que des empreintes SHA-256 et des métadonnées : jamais d'image ni de donnée médicale. Le démarrage de l'ensemble (réseau, gateway, API) est décrit dans le `README.md` à la racine ; ce fichier détaille la partie Fabric et la traçabilité.

## Architecture

    API FastAPI / orchestrateur
            |  ArtifactRecorder.record(case_id, type, octets)
            v
    CaseStorage (storage/cases/CASE_001/...)  +  sha256_file
            |  BlockchainClient (HTTP + clé API)
            v
    Gateway Node.js (127.0.0.1:3000)
            |
            v
    Hyperledger Fabric (mychannel, chaincode neurotrace)

## Prérequis
- WSL (Ubuntu 24), Docker, Node.js 18+, Python 3.12 (+ `python3.12-venv`), jq
- Hyperledger Fabric 2.5.16 et CA 1.5.17 dans `~/fabric-samples` (`bash scripts/check_env.sh`)

## Installation (une seule fois)
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    (cd blockchain/gateway && npm install)
    openssl rand -hex 16 > ~/.neurotrace_key && chmod 600 ~/.neurotrace_key

La clé API reste dans votre dossier personnel : ne la mettez jamais dans Git.

## Démarrage
1. Réseau + chaincode (arrête, relance, déploie et teste ; attendu : `11 OK, 0 KO`) :

        bash blockchain/scripts/reset_all.sh

2. Gateway, dans un terminal à part (à relancer après chaque `reset_all.sh`) :

        cd blockchain/gateway
        export GATEWAY_API_KEY="$(cat ~/.neurotrace_key)"
        node server.js

3. Dans chaque terminal Python :

        source .venv/bin/activate
        export GATEWAY_API_KEY="$(cat ~/.neurotrace_key)"

Après un `reset_all.sh`, le registre est vidé : les anciens dossiers `storage/cases/CASE_*` ne correspondent plus à rien et peuvent être supprimés.

## Tests et démonstrations
    python -m pytest backend traceability -q       # gateway lancé et clé exportée : aucun test ignoré
    python scripts/simulate_pipeline.py            # cas simulé, client en mémoire
    python scripts/simulate_pipeline.py --real     # cas simulé sur le vrai Fabric
    python scripts/fraud_demo.py                   # scénario de fraude

La démonstration de fraude enregistre un cas, modifie `prediction.json` sur le disque, puis montre le passage de `INTEGRITY_VERIFIED` à `MODIFICATION_DETECTED`. Le fichier est restauré à la fin.

## Utilisation depuis Python
    from traceability.recorder import ArtifactRecorder
    from traceability.blockchain_client import BlockchainClient
    from traceability.verify import verify_case

    rec = ArtifactRecorder(BlockchainClient())     # en développement : FakeBlockchainClient()
    rec.record("CASE_001", "PREDICTION", prediction_bytes, model_version="1.0.0")
    verify_case("CASE_001")                        # INTEGRITY_VERIFIED ou MODIFICATION_DETECTED

`record` est rejouable sans risque après une panne. Pour un arrêt précoce, passer un `parent_artifact_id` explicite à `FINAL_RESULT`.

## Règles
- Org1 enregistre, Org2 ne peut que lire.
- Un artefact enregistré n'est jamais modifié ni écrasé.
- Le timestamp est l'heure de la transaction proposée par le client : identique sur tous les peers, mais pas une horloge de confiance.
- Statuts de vérification : `INTEGRITY_VERIFIED` ou `MODIFICATION_DETECTED`.
- Aucune clé, aucun modèle, aucune donnée médicale dans Git.

## Dépannage
- `401 : Clé API manquante ou invalide` : `GATEWAY_API_KEY` n'est pas exportée dans ce terminal.
- `Service blockchain injoignable` : le gateway est éteint.
- `ECONNREFUSED 127.0.0.1:7051` (503 du gateway) : le réseau Fabric est éteint ; relancer `reset_all.sh` puis le gateway.
- `Aucun artefact enregistré pour CASE_...` après un `reset_all.sh` : le registre a été vidé.
