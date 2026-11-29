"""Point de branchement de l'orchestrateur.

Par défaut : le vrai orchestrateur (orchestrator/), avec le modèle chargé une seule fois au démarrage.
StubOrchestrator (données synthétiques, même interface run(case_id, png_bytes)) reste disponible :
pour les tests de l'API, ou avec NEUROTRACE_ORCHESTRATOR=stub (démarrage rapide, sans modèle).
"""
import json
import os
from pathlib import Path

from traceability.recorder import ArtifactRecorder


def _png(label, case_id):
    return b"\x89PNG\r\n\x1a\n" + f"SYNTHETIC {label} {case_id}".encode()


def _js(obj):
    return json.dumps(obj, indent=2).encode()


class StubOrchestrator:
    def __init__(self, recorder: ArtifactRecorder):
        self.rec = recorder

    def run(self, case_id: str, png_bytes: bytes) -> dict:
        r = self.rec.record
        r(case_id, "ORIGINAL_IMAGE", png_bytes)
        r(case_id, "PREPROCESSED_IMAGE", _png("preprocessed", case_id))
        r(case_id, "FEATURES", _js({"case_id": case_id, "simulated": True, "operations": []}), "1.0.0")
        r(case_id, "PREDICTION", _js({"case_id": case_id, "simulated": True, "predicted_class": "glioma",
                                      "confidence": 0.92}), "1.0.0")
        r(case_id, "VALIDATION", _js({"case_id": case_id, "simulated": True, "status": "ACCEPTED"}), "1.0.0")
        r(case_id, "EXPLANATION", _png("gradcam", case_id), "1.0.0")
        final = {"case_id": case_id, "simulated": True, "predicted_class": "glioma",
                 "confidence": 0.92, "status": "ACCEPTED"}
        r(case_id, "FINAL_RESULT", _js(final), "1.0.0")
        return final


DEFAULT_MODEL = Path(__file__).resolve().parents[1] / "ai" / "models" / "neurotrace_model.pt"


def build_orchestrator(recorder: ArtifactRecorder):
    """Appelée UNE fois au démarrage de l'API : c'est ici que le modèle est chargé."""
    if os.environ.get("NEUROTRACE_ORCHESTRATOR") == "stub":
        return StubOrchestrator(recorder)
    from ai.inference import load_model           # import tardif : torch n'est chargé que si besoin
    from orchestrator import Orchestrator
    model = load_model(os.environ.get("NEUROTRACE_MODEL", DEFAULT_MODEL))   # ModelLoadError si absent
    return Orchestrator(recorder, model)
