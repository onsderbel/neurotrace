"""API FastAPI NeuroTrace : upload, résultat, historique blockchain, vérification d'intégrité."""
import io
import json

from pathlib import Path as FsPath

from fastapi import FastAPI, File, HTTPException, Path, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError

from traceability.blockchain_client import BlockchainClient, BlockchainError
from traceability.case_ids import next_case_id
from traceability.recorder import ArtifactRecorder
from traceability.storage import CaseStorage
from traceability.verify import verify_case

from .pipeline import build_orchestrator

MAX_UPLOAD = 10 * 1024 * 1024          # 10 Mo
ALLOWED_FORMATS = {"JPEG", "PNG"}       # formats de l'énoncé (jpg, jpeg, png)
CASE_PATTERN = r"^CASE_\d{3,}$"
Image.MAX_IMAGE_PIXELS = 50_000_000
FRONTEND = FsPath(__file__).resolve().parents[1] / "frontend" / "index.html"
# Liste fermée des fichiers qu'on peut lire : ceux de la chaîne de provenance, rien d'autre
CASE_FILES = {"original.png", "preprocessed.png", "features.json", "prediction.json",
              "validation.json", "gradcam.png", "final_result.json"}


def to_png(data: bytes) -> bytes:
    """Convertit l'image téléversée en PNG RGB (le contrat impose original.png)."""
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ALLOWED_FORMATS:      # on regarde le contenu, pas l'extension du nom
            raise ValueError(f"format {img.format} non accepté (JPEG ou PNG uniquement)")
        img.load()                       # décodage complet : détecte les fichiers tronqués
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="PNG")
        return buf.getvalue()
    except UnidentifiedImageError:
        raise ValueError("Image invalide : le fichier n'est pas une image JPEG ou PNG lisible") from None
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise ValueError(f"Image invalide : {e}") from e


def create_app(client=None, storage=None, orchestrator=None) -> FastAPI:
    client = client or BlockchainClient()
    storage = storage or CaseStorage()
    orchestrator = orchestrator or build_orchestrator(ArtifactRecorder(client, storage))
    app = FastAPI(title="NeuroTrace API")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/", include_in_schema=False)
    def interface():
        """Interface web (une seule page : frontend/index.html)."""
        return FileResponse(FRONTEND, media_type="text/html")

    @app.get("/cases/{case_id}/files/{name}")
    def case_file(name: str, case_id: str = Path(pattern=CASE_PATTERN)):
        """Fichier hors chaîne d'un cas (pour l'affichage). Pour savoir s'il est intact : /verify."""
        if name not in CASE_FILES:
            raise HTTPException(404, f"Fichier inconnu : {name}")
        p = storage.path(case_id, name)
        if not p.is_file():
            raise HTTPException(404, f"{name} absent pour {case_id}")
        # no-store : après une falsification (démo), le navigateur doit relire le fichier modifié
        return FileResponse(p, headers={"Cache-Control": "no-store"})

    @app.post("/cases", status_code=201)
    def create_case(file: UploadFile = File(...)):
        data = file.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Fichier trop volumineux (10 Mo maximum)")
        try:
            png = to_png(data)
        except ValueError as e:
            raise HTTPException(400, str(e))
        try:
            case_id = next_case_id(storage, client)
        except BlockchainError as e:
            raise HTTPException(502, f"Blockchain indisponible : {e}")
        try:
            result = orchestrator.run(case_id, png)
        except BlockchainError as e:
            raise HTTPException(502, {"case_id": case_id, "error": f"Enregistrement blockchain interrompu : {e}"})
        return {"case_id": case_id, "result": result}

    @app.get("/cases/{case_id}")
    def get_case(case_id: str = Path(pattern=CASE_PATTERN)):
        p = storage.path(case_id, "final_result.json")
        if not p.is_file():
            raise HTTPException(404, f"Aucun résultat pour {case_id}")
        return {"case_id": case_id, "result": json.loads(p.read_text(encoding="utf-8"))}

    @app.get("/cases/{case_id}/history")
    def history(case_id: str = Path(pattern=CASE_PATTERN)):
        try:
            artifacts = client.get_case_history(case_id)
        except BlockchainError as e:
            raise HTTPException(502, f"Blockchain indisponible : {e}")
        if not artifacts:
            raise HTTPException(404, f"Aucun artefact enregistré pour {case_id}")
        return {"case_id": case_id, "artifacts": artifacts}

    @app.post("/cases/{case_id}/verify")
    def verify(case_id: str = Path(pattern=CASE_PATTERN)):
        try:
            return verify_case(case_id, client, storage)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except BlockchainError as e:
            raise HTTPException(502, f"Blockchain indisponible : {e}")

    return app
