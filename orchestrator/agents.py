"""Les agents spécialisés de NeuroTrace.

Un agent = un métier, comme dans un hôpital : le manipulateur prépare l'image, le radiologue
(l'IA) l'analyse et montre où il a regardé, le contrôleur qualité valide, et le notaire
(la blockchain) enregistre l'empreinte de chaque pièce. Aucun agent ne décide de la suite :
c'est l'orchestrateur qui enchaîne les étapes selon leurs résultats.

Chaque agent consigne ses actions dans le journal (ActionLog) qu'on lui passe.
Pas de LLM : des règles explicites, qu'on peut expliquer ligne par ligne.
"""
from __future__ import annotations

import io
import json
import threading
import time

from PIL import Image

from ai.explainability import overlay_heatmap
from ai.preprocessing import InvalidImageError, preprocess_file, save_preprocessed_image
from ai.validation import validate
from traceability.verify import STATUS_OK, verify_case

from .journal import ERROR, OK, STOPPED, ActionLog


def to_json_bytes(obj) -> bytes:
    """JSON lisible et stable (mêmes données -> mêmes octets -> même SHA-256)."""
    return json.dumps(obj, indent=2, ensure_ascii=False).encode("utf-8")


class PreprocessingAgent:
    """Vérifie l'image et la prépare comme pendant l'entraînement du modèle."""
    name = "PreprocessingAgent"

    def __init__(self, config):
        self.config = config            # lue dans le fichier du modèle (mêmes réglages qu'à l'entraînement)

    def run(self, image_path, log: ActionLog):
        t = time.perf_counter()
        try:
            result = preprocess_file(image_path, self.config)
        except InvalidImageError as e:
            log.add(self.name, "preprocess", STOPPED, f"Image refusée ({e.code}) : {e.message}", t)
            raise
        steps = [s["name"] for s in result.summary["steps"] if s.get("applied")]
        log.add(self.name, "preprocess", OK, "Étapes appliquées : " + ", ".join(steps), t)
        png = io.BytesIO()
        save_preprocessed_image(result, png)
        return result, png.getvalue()


class InferenceAgent:
    """Prédit la classe et produit l'explication Grad-CAM."""
    name = "InferenceAgent"

    def __init__(self, model):
        self.model = model
        # Le modèle est partagé entre les requêtes de l'API. Grad-CAM pose des « crochets » sur le
        # réseau pendant le calcul : deux analyses simultanées se mélangeraient. Le verrou les met en file.
        self._lock = threading.Lock()

    def run(self, tensor, case_id: str, image_rgb, log: ActionLog):
        t = time.perf_counter()
        with self._lock:
            prediction = self.model.predict(tensor, case_id=case_id)
            log.add(self.name, "predict", OK,
                    f"{prediction['predicted_class']} (confiance {prediction['confidence']:.4f})", t)
            t = time.perf_counter()
            cam, explanation = self.model.explain(tensor, prediction=prediction)
        overlay = io.BytesIO()
        Image.fromarray(overlay_heatmap(image_rgb, cam)).save(overlay, format="PNG")
        area = explanation["cam_summary"].get("high_activation_area_ratio")
        log.add(self.name, "explain", OK, f"Grad-CAM calculé (zone chaude : {area:.0%} de l'image)", t)
        return prediction, explanation, overlay.getvalue()


class ValidationAgent:
    """Applique les règles de validation (seuils de confiance, qualité, cohérence, intégrité)."""
    name = "ValidationAgent"

    def run(self, prediction, preprocess_summary, explanation, previous_steps_verified, log: ActionLog):
        t = time.perf_counter()
        result = validate(prediction, preprocess_summary, explanation,
                          previous_steps_verified=previous_steps_verified)
        log.add(self.name, "validate", OK, f"{result['status']} : " + " | ".join(result["reasons"]), t)
        return result


class TraceabilityAgent:
    """Range chaque pièce hors chaîne, enregistre son SHA-256 sur Fabric, et vérifie l'intégrité."""
    name = "TraceabilityAgent"

    def __init__(self, recorder):
        self.recorder = recorder        # ArtifactRecorder de la binôme (stockage + SHA-256 + Fabric)

    def record(self, case_id, artifact_type, data: bytes, log: ActionLog, model_version=None,
               parent_artifact_id="auto") -> dict:
        t = time.perf_counter()
        try:
            art = self.recorder.record(case_id, artifact_type, data, model_version, parent_artifact_id)
        except Exception as e:
            log.add(self.name, f"record {artifact_type}", ERROR, f"{type(e).__name__} : {e}", t)
            raise
        log.add(self.name, f"record {artifact_type}", OK, f"sha256 {art['sha256'][:12]}… enregistré", t)
        return art

    def image_path(self, case_id: str):
        return self.recorder.storage.path(case_id, "original.png")

    def verify(self, case_id: str, log: ActionLog) -> dict:
        t = time.perf_counter()
        report = verify_case(case_id, self.recorder.client, self.recorder.storage)
        bad = [a["file"] for a in report["artifacts"] if a["status"] != STATUS_OK]
        detail = (f"{len(report['artifacts'])} artefacts intègres" if not bad
                  else "Modification détectée : " + ", ".join(bad))
        log.add(self.name, "verify", OK if not bad else STOPPED, detail, t)
        return report
