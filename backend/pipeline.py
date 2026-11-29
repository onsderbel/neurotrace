"""Point de branchement de l'orchestrateur.

Aujourd'hui : un orchestrateur SIMULÉ (données synthétiques) avec la même interface que celui
d'Ons : run(case_id, png_bytes). Quand le sien est prêt, seule build_orchestrator() change.
"""
import json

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


def build_orchestrator(recorder: ArtifactRecorder):
    """Appelée UNE fois au démarrage de l'API (c'est aussi là qu'on chargera le modèle d'Ons)."""
    return StubOrchestrator(recorder)   # Ons : return Orchestrator(recorder, ...) après load_model()
