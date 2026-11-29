"""Tests de l'orchestrateur et des agents.

La plupart utilisent un FAUX modèle (réponses choisies à l'avance) : on teste les décisions de
l'orchestrateur, pas la précision de l'IA. Le dernier test utilise le vrai modèle s'il est présent.
"""
import io
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from ai.explainability import DISCLAIMER, METHOD, summarize_cam
from ai.preprocessing import PreprocessConfig
from orchestrator import Orchestrator
from traceability.blockchain_client import BlockchainError
from traceability.fake_client import FakeBlockchainClient
from traceability.recorder import ArtifactRecorder
from traceability.storage import CaseStorage
from traceability.verify import STATUS_KO, STATUS_OK, verify_case

CLASSES = ["glioma", "meningioma", "notumor", "pituitary"]
FULL_CHAIN = ["ORIGINAL_IMAGE", "PREPROCESSED_IMAGE", "FEATURES", "PREDICTION",
              "VALIDATION", "EXPLANATION", "FINAL_RESULT"]
ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "ai" / "models" / "neurotrace_model.pt"


class FakeModel:
    """Même interface que NeuroTraceModel, réponses fixées par le test."""
    model_id, model_version = "resnet18_brain_mri", "1.0.0"

    def __init__(self, cls="glioma", confidence=0.995, fail=False, on_predict=None):
        self.cls, self.confidence, self.fail, self.on_predict = cls, confidence, fail, on_predict

    def preprocess_config(self):
        return PreprocessConfig()

    def predict(self, tensor, case_id=None):
        if self.fail:
            raise RuntimeError("panne simulée du modèle")
        if self.on_predict:
            self.on_predict(case_id)
        rest = round((1 - self.confidence) / 3, 4)
        scores = {c: (self.confidence if c == self.cls else rest) for c in CLASSES}
        return {"case_id": case_id, "predicted_class": self.cls, "class_scores": scores,
                "confidence": self.confidence, "model_id": self.model_id, "model_version": self.model_version}

    def explain(self, tensor, target_class=None, prediction=None):
        cam = np.zeros((224, 224), np.float32)
        cam[90:130, 90:130] = 1.0                           # petite zone chaude au centre
        return cam, {"method": METHOD, "target_layer": "layer4[-1]",
                     "target_class": prediction["predicted_class"], "model_id": self.model_id,
                     "model_version": self.model_version, "cam_summary": summarize_cam(cam),
                     "disclaimer": DISCLAIMER}


def png(arr) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.asarray(arr, np.uint8)).save(buf, format="PNG")
    return buf.getvalue()


def textured_image(size=256):
    """Image synthétique contrastée et nette (passe les contrôles de qualité). Aucune donnée médicale."""
    return png(np.random.default_rng(0).integers(0, 256, (size, size)))


@pytest.fixture
def env(tmp_path):
    client, storage = FakeBlockchainClient(), CaseStorage(root=tmp_path)
    return ArtifactRecorder(client, storage), client, storage


def run(env, model, data=None, case_id="CASE_001"):
    recorder, client, storage = env
    return Orchestrator(recorder, model).run(case_id, data or textured_image())


def chain(client, case_id="CASE_001"):
    return [a["artifact_type"] for a in client.get_case_history(case_id)]


def read_json(storage, name, case_id="CASE_001"):
    return json.loads(storage.path(case_id, name).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ tests minimums de l'énoncé

def test_image_valide_chaine_complete_acceptee(env):
    _, client, storage = env
    final = run(env, FakeModel(confidence=0.995))
    assert final["status"] == "ACCEPTED" and final["status_label"] == "Accepté"
    assert final["predicted_class"] == "glioma"
    assert chain(client) == FULL_CHAIN
    assert all(len(a["tx_id"]) == 64 for a in client.get_case_history("CASE_001"))
    assert read_json(storage, "final_result.json") == final          # ce qui est renvoyé = ce qui est haché
    assert read_json(storage, "prediction.json")["confidence"] == 0.995
    assert read_json(storage, "features.json")["module"] == "preprocessing"
    assert final["integrity_before_validation"] == STATUS_OK


def test_artefacts_intacts_integrite_verifiee(env):
    _, client, storage = env
    run(env, FakeModel())
    assert verify_case("CASE_001", client, storage)["status"] == STATUS_OK


def test_modification_apres_coup_detectee(env):
    _, client, storage = env
    run(env, FakeModel())
    p = storage.path("CASE_001", "prediction.json")
    p.write_text(p.read_text(encoding="utf-8").replace("glioma", "notumor", 1), encoding="utf-8")
    report = verify_case("CASE_001", client, storage)
    assert report["status"] == STATUS_KO
    assert [a["file"] for a in report["artifacts"] if a["status"] != STATUS_OK] == ["prediction.json"]


def test_image_invalide_rejetee_sans_plantage(env):
    _, client, storage = env
    final = run(env, FakeModel(), data=png(np.full((256, 256), 128)))   # image uniforme
    assert final["status"] == "REJECTED"
    assert final["stopped_at"] == "preprocessing"
    assert final["error"]["code"] == "UNIFORM_IMAGE"
    assert chain(client) == ["ORIGINAL_IMAGE", "FINAL_RESULT"]         # le refus est tracé
    assert client.get_artifact("ART_CASE_001_final")["parent_artifact_id"] == "ART_CASE_001_original"
    assert verify_case("CASE_001", client, storage)["status"] == STATUS_OK


def test_confiance_faible_revision_requise(env):
    _, client, _ = env
    final = run(env, FakeModel(confidence=0.83))
    assert final["status"] == "REVIEW_REQUIRED" and final["status_label"] == "Révision requise"
    assert chain(client) == FULL_CHAIN


# ------------------------------------------------------------------ autres décisions de l'orchestrateur

def test_image_trop_petite(env):
    final = run(env, FakeModel(), data=textured_image(32))
    assert final["status"] == "REJECTED" and final["error"]["code"] == "TOO_SMALL"


def test_confiance_tres_faible_rejet_mais_chaine_complete(env):
    _, client, _ = env
    final = run(env, FakeModel(confidence=0.5))
    assert final["status"] == "REJECTED" and final["stopped_at"] is None
    assert chain(client) == FULL_CHAIN                                 # on garde la trace du pourquoi


def test_notumor_seuil_renforce(env):
    final = run(env, FakeModel(cls="notumor", confidence=0.995))      # 0.995 < 0.999
    assert final["status"] == "REVIEW_REQUIRED"


def test_panne_du_modele_tracee(env):
    _, client, storage = env
    final = run(env, FakeModel(fail=True))
    assert final["status"] == "ERROR" and final["stopped_at"] == "inference"
    assert final["error"]["code"] == "INFERENCE_FAILED"
    assert chain(client) == ["ORIGINAL_IMAGE", "PREPROCESSED_IMAGE", "FEATURES", "FINAL_RESULT"]
    assert client.get_artifact("ART_CASE_001_final")["parent_artifact_id"] == "ART_CASE_001_features"
    assert verify_case("CASE_001", client, storage)["status"] == STATUS_OK


def test_modification_pendant_le_traitement_bloque_la_validation(env):
    _, client, storage = env

    def tamper(case_id):              # un « fraudeur » modifie l'image prétraitée pendant l'analyse
        p = storage.path(case_id, "preprocessed.png")
        p.write_bytes(p.read_bytes() + b"x")

    final = run(env, FakeModel(confidence=0.995, on_predict=tamper))
    assert final["integrity_before_validation"] == STATUS_KO
    assert final["status"] == "REJECTED"
    checks = {c["name"]: c["result"] for c in read_json(storage, "validation.json")["checks"]}
    assert checks["previous_steps_integrity"] == "FAIL"
    assert chain(client) == FULL_CHAIN


def test_blockchain_injoignable_remonte_a_l_api(env):
    _, client, _ = env

    def down(artifact):
        raise BlockchainError("Service blockchain injoignable")

    client.register_artifact = down
    with pytest.raises(BlockchainError):
        run(env, FakeModel())


# ------------------------------------------------------------------ journal des actions

def test_journal_consigne_chaque_agent(env):
    final = run(env, FakeModel())
    journal = final["journal"]
    assert [e["step"] for e in journal] == list(range(1, len(journal) + 1))
    agents = {e["agent"] for e in journal}
    assert agents == {"Orchestrator", "PreprocessingAgent", "InferenceAgent",
                      "ValidationAgent", "TraceabilityAgent"}
    actions = [e["action"] for e in journal]
    assert actions.index("predict") < actions.index("verify") < actions.index("validate")
    assert journal[-1]["action"] == "decide"


def test_journal_falsifie_detecte(env):
    _, client, storage = env
    run(env, FakeModel())
    p = storage.path("CASE_001", "final_result.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    data["journal"] = data["journal"][:2]                              # on efface des actions
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    assert verify_case("CASE_001", client, storage)["status"] == STATUS_KO


# ------------------------------------------------------------------ avec le vrai modèle

@pytest.mark.skipif(not MODEL_PATH.is_file(), reason="modèle .pt absent (non versionné)")
def test_vrai_modele_de_bout_en_bout(env):
    from ai.inference import load_model

    _, client, storage = env
    sample = ROOT / "samples" / "glioma_exemple.jpg"
    if sample.is_file():
        with Image.open(sample) as im:
            data = png(np.array(im.convert("RGB")))
    else:
        data = textured_image()
    recorder = env[0]
    final = Orchestrator(recorder, load_model(MODEL_PATH)).run("CASE_001", data)
    assert final["status"] in ("ACCEPTED", "REVIEW_REQUIRED", "REJECTED")
    assert final["model_id"] == "resnet18_brain_mri"
    assert chain(client) == FULL_CHAIN
    assert verify_case("CASE_001", client, storage)["status"] == STATUS_OK
