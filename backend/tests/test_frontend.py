"""Tests de l'interface web et de la route qui sert les fichiers d'un cas."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app import create_app
from backend.pipeline import StubOrchestrator
from traceability.fake_client import FakeBlockchainClient
from traceability.recorder import ArtifactRecorder
from traceability.storage import CaseStorage


@pytest.fixture
def c(tmp_path):
    client, storage = FakeBlockchainClient(), CaseStorage(root=tmp_path)
    stub = StubOrchestrator(ArtifactRecorder(client, storage))
    c = TestClient(create_app(client=client, storage=storage, orchestrator=stub))
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (120, 30, 200)).save(buf, format="PNG")
    assert c.post("/cases", files={"file": ("irm.png", buf.getvalue(), "image/png")}).status_code == 201
    return c


def test_page_web_servie(c):
    r = c.get("/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "NeuroTrace" in r.text and "pas un diagnostic" in r.text


def test_fichier_du_cas_servi_sans_cache(c):
    r = c.get("/cases/CASE_001/files/gradcam.png")
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    assert r.headers["cache-control"] == "no-store"
    assert c.get("/cases/CASE_001/files/final_result.json").json()["case_id"] == "CASE_001"


@pytest.mark.parametrize("name", ["secret.txt", "..%2F..%2Fpytest.ini", "%2E%2E"])
def test_seuls_les_fichiers_de_la_chaine_sont_lisibles(c, name):
    assert c.get(f"/cases/CASE_001/files/{name}").status_code == 404


def test_fichier_absent_ou_cas_mal_forme(c):
    assert c.get("/cases/CASE_999/files/gradcam.png").status_code == 404
    assert c.get("/cases/ABC/files/gradcam.png").status_code == 422
