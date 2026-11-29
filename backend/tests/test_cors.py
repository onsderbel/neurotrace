from fastapi.testclient import TestClient

from backend.app import create_app
from traceability.fake_client import FakeBlockchainClient
from traceability.storage import CaseStorage

ORIGIN = "http://localhost:5173"


def make_client(tmp_path):
    app = create_app(client=FakeBlockchainClient(), storage=CaseStorage(root=tmp_path), orchestrator=object())
    return TestClient(app)


def test_cors_actif_si_configure(tmp_path, monkeypatch):
    monkeypatch.setenv("NEUROTRACE_CORS_ORIGINS", ORIGIN)
    r = make_client(tmp_path).options(
        "/cases", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == ORIGIN


def test_cors_inactif_par_defaut(tmp_path, monkeypatch):
    monkeypatch.delenv("NEUROTRACE_CORS_ORIGINS", raising=False)
    r = make_client(tmp_path).get("/health", headers={"Origin": ORIGIN})
    assert "access-control-allow-origin" not in r.headers
