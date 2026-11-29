import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app import create_app
from backend.pipeline import StubOrchestrator
from traceability.blockchain_client import BlockchainError
from traceability.fake_client import FakeBlockchainClient
from traceability.recorder import ArtifactRecorder
from traceability.storage import CaseStorage
from traceability.verify import STATUS_KO, STATUS_OK


def make_jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (120, 30, 200)).save(buf, format="JPEG")
    return buf.getvalue()


def upload(c, data=None):
    return c.post("/cases", files={"file": ("irm.jpg", data or make_jpeg(), "image/jpeg")})


@pytest.fixture
def env(tmp_path):
    client, storage = FakeBlockchainClient(), CaseStorage(root=tmp_path)
    # Orchestrateur simulé : ces tests portent sur l'API, pas sur l'IA (voir orchestrator/tests)
    stub = StubOrchestrator(ArtifactRecorder(client, storage))
    return TestClient(create_app(client=client, storage=storage, orchestrator=stub)), client, storage


def test_upload_complet(env):
    c, client, storage = env
    r = upload(c)
    assert r.status_code == 201
    body = r.json()
    assert body["case_id"] == "CASE_001"
    assert body["result"]["status"] == "ACCEPTED"
    assert storage.path("CASE_001", "original.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(c.get("/cases/CASE_001/history").json()["artifacts"]) == 7
    assert c.get("/cases/CASE_001").json()["result"]["status"] == "ACCEPTED"
    assert c.post("/cases/CASE_001/verify").json()["status"] == STATUS_OK


def test_identifiants_croissants(env):
    c, _, _ = env
    assert upload(c).json()["case_id"] == "CASE_001"
    assert upload(c).json()["case_id"] == "CASE_002"


def test_identifiant_saute_si_deja_sur_la_blockchain(env):
    c, client, _ = env
    client.register_artifact({"artifact_id": "ART_CASE_001_original", "case_id": "CASE_001",
                              "artifact_type": "ORIGINAL_IMAGE", "sha256": "0" * 64, "storage_ref": "r"})
    assert upload(c).json()["case_id"] == "CASE_002"


def test_image_invalide(env):
    c, _, storage = env
    r = upload(c, b"ceci n'est pas une image")
    assert r.status_code == 400
    assert "Image invalide" in r.json()["detail"]
    assert not any(storage.root.glob("CASE_*"))          # aucun cas créé


def test_fichier_trop_gros(env, monkeypatch):
    c, _, _ = env
    monkeypatch.setattr("backend.app.MAX_UPLOAD", 10)
    assert upload(c).status_code == 413


def test_verification_detecte_modification(env):
    c, _, storage = env
    upload(c)
    storage.path("CASE_001", "prediction.json").write_bytes(b"truque")
    assert c.post("/cases/CASE_001/verify").json()["status"] == STATUS_KO


def test_cas_inconnu(env):
    c, _, _ = env
    assert c.get("/cases/CASE_999").status_code == 404
    assert c.get("/cases/CASE_999/history").status_code == 404
    assert c.post("/cases/CASE_999/verify").status_code == 404


def test_identifiant_mal_forme(env):
    c, _, _ = env
    assert c.get("/cases/CASE_ABC").status_code == 422


def test_blockchain_indisponible(env):
    c, client, _ = env

    def down(case_id):
        raise BlockchainError("Service blockchain injoignable")

    client.get_case_history = down
    assert upload(c).status_code == 502


def test_format_non_accepte(env):
    c, _, storage = env
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (10, 200, 30)).save(buf, format="GIF")
    r = c.post("/cases", files={"file": ("irm.png", buf.getvalue(), "image/png")})   # extension trompeuse
    assert r.status_code == 400 and "JPEG ou PNG" in r.json()["detail"]
    assert not any(storage.root.glob("CASE_*"))
