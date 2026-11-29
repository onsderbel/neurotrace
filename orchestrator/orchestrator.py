"""Orchestrateur : enchaîne les agents selon leurs résultats et consigne tout.

Interface attendue par l'API (backend/pipeline.py) : Orchestrator.run(case_id, png_bytes) -> dict

Déroulement normal (chaîne de provenance de l'énoncé et du recorder) :
  ORIGINAL_IMAGE -> PREPROCESSED_IMAGE -> FEATURES -> PREDICTION -> VALIDATION -> EXPLANATION -> FINAL_RESULT

Décisions de l'orchestrateur :
  - image invalide              -> arrêt : FINAL_RESULT « REJECTED » relié directement à ORIGINAL_IMAGE ;
  - erreur du modèle ou autre   -> arrêt : FINAL_RESULT « ERROR » relié à la dernière pièce enregistrée ;
  - modification détectée avant la validation -> la validation reçoit previous_steps_verified=False
                                   (elle rejette le cas), et la chaîne est quand même terminée ;
  - rejet par la validation     -> la chaîne est terminée normalement (on garde la trace du pourquoi) ;
  - blockchain injoignable      -> BlockchainError remonte à l'API (réponse 502) : sans notaire,
                                   on ne peut rien enregistrer, il ne faut pas faire semblant.

Grad-CAM est calculé AVANT la validation (la validation contrôle la cohérence de l'explication),
mais enregistré APRÈS, dans l'ordre de la chaîne de l'énoncé. Ce que la validation a utilisé est
écrit dans validation.json (contrôle « explanation_consistency »).
"""
from __future__ import annotations

import time

from ai.preprocessing import InvalidImageError
from traceability.blockchain_client import BlockchainError
from traceability.verify import STATUS_OK

from .agents import (InferenceAgent, PreprocessingAgent, TraceabilityAgent, ValidationAgent,
                     to_json_bytes)
from .journal import ERROR, ActionLog

ORCHESTRATOR_VERSION = "1.0.0"
NAME = "Orchestrator"

LABELS = {
    "ACCEPTED": "Accepté",
    "REVIEW_REQUIRED": "Révision requise",
    "REJECTED": "Rejeté",
    "ERROR": "Erreur de traitement",
}
DISCLAIMER = "Prototype pédagogique : ce résultat n'est pas un diagnostic médical."


class Orchestrator:
    def __init__(self, recorder, model):
        self.model = model
        self.preprocessing = PreprocessingAgent(model.preprocess_config())
        self.inference = InferenceAgent(model)
        self.validation = ValidationAgent()
        self.traceability = TraceabilityAgent(recorder)

    # ------------------------------------------------------------------ point d'entrée

    def run(self, case_id: str, png_bytes: bytes) -> dict:
        log = ActionLog(case_id)
        t0 = time.perf_counter()
        log.add(NAME, "start", "OK", f"Analyse du cas {case_id} (orchestrateur {ORCHESTRATOR_VERSION})")
        ctx = {"case_id": case_id, "log": log, "last": None, "integrity": None,
               "prediction": None, "explanation": None, "validation": None}
        try:
            return self._pipeline(ctx, png_bytes, t0)
        except BlockchainError:
            raise                                   # l'API répond 502
        except Exception as e:                      # garde-fou : jamais de plantage silencieux
            if ctx["last"] is None:
                raise                               # rien d'enregistré : on ne peut pas tracer l'erreur
            log.add(NAME, "error", ERROR, f"Erreur inattendue : {type(e).__name__} : {e}")
            return self._finish(ctx, "ERROR", stopped_at="inference_or_later",
                                error={"code": type(e).__name__, "message": str(e)}, t0=t0)

    # ------------------------------------------------------------------ étapes

    def _record(self, ctx, artifact_type, data, model_version=None, parent="auto"):
        art = self.traceability.record(ctx["case_id"], artifact_type, data, ctx["log"],
                                       model_version, parent)
        ctx["last"] = art["artifact_id"]
        return art

    def _pipeline(self, ctx, png_bytes, t0) -> dict:
        case_id, log, version = ctx["case_id"], ctx["log"], self.model.model_version

        # 1. L'image d'origine est enregistrée en premier : c'est elle, et pas une copie, qui sera prétraitée.
        self._record(ctx, "ORIGINAL_IMAGE", png_bytes)

        # 2. Prétraitement. Image invalide -> arrêt propre, la trace du refus est gardée.
        try:
            pre, pre_png = self.preprocessing.run(self.traceability.image_path(case_id), log)
        except InvalidImageError as e:
            return self._finish(ctx, "REJECTED", stopped_at="preprocessing", error=e.to_dict(), t0=t0)
        self._record(ctx, "PREPROCESSED_IMAGE", pre_png)
        self._record(ctx, "FEATURES", to_json_bytes(pre.summary), version)

        # 3. Prédiction + Grad-CAM. Une erreur ici remonte au garde-fou de run() -> FINAL_RESULT « ERROR ».
        try:
            prediction, explanation, gradcam_png = self.inference.run(pre.tensor, case_id, pre.image_rgb, log)
        except Exception as e:
            log.add(self.inference.name, "predict/explain", ERROR, f"{type(e).__name__} : {e}")
            return self._finish(ctx, "ERROR", stopped_at="inference",
                                error={"code": "INFERENCE_FAILED", "message": f"{type(e).__name__} : {e}"}, t0=t0)
        ctx["prediction"], ctx["explanation"] = prediction, explanation
        self._record(ctx, "PREDICTION", to_json_bytes(prediction), version)

        # 4. Avant de valider : les pièces déjà enregistrées sont-elles intactes ?
        report = self.traceability.verify(case_id, log)
        ctx["integrity"] = report["status"]
        intact = report["status"] == STATUS_OK

        # 5. Validation (un FAIL d'intégrité donne REJECTED).
        validation = self.validation.run(prediction, pre.summary, explanation, intact, log)
        ctx["validation"] = validation
        self._record(ctx, "VALIDATION", to_json_bytes(validation), version)
        self._record(ctx, "EXPLANATION", gradcam_png, version)

        return self._finish(ctx, validation["status"], t0=t0)

    def _finish(self, ctx, status, t0, stopped_at=None, error=None) -> dict:
        """Construit final_result.json (avec le journal) et l'enregistre, relié à la dernière pièce."""
        case_id, log = ctx["case_id"], ctx["log"]
        pred, val = ctx["prediction"] or {}, ctx["validation"] or {}
        if error and status == "REJECTED":
            reasons = [error["message"]]
        elif error:
            reasons = ["Le traitement n'a pas pu aller au bout : " + error["message"]]
        else:
            reasons = val.get("reasons", [])
        log.add(NAME, "decide", "OK", f"Décision finale : {status}"
                + (f" (arrêt à l'étape {stopped_at})" if stopped_at else ""), t0)

        final = {
            "case_id": case_id,
            "status": status,
            "status_label": LABELS[status],
            "predicted_class": pred.get("predicted_class"),
            "confidence": pred.get("confidence"),
            "class_scores": pred.get("class_scores"),
            "model_id": pred.get("model_id", self.model.model_id),
            "model_version": pred.get("model_version", self.model.model_version),
            "reasons": reasons,
            "stopped_at": stopped_at,
            "error": error,
            "integrity_before_validation": ctx["integrity"],
            "explanation": ctx["explanation"],
            "orchestrator_version": ORCHESTRATOR_VERSION,
            "disclaimer": DISCLAIMER,
            "journal": log.to_list(),
        }
        # Parent explicite : en cas d'arrêt précoce, le parent « par défaut » n'existe pas.
        self._record(ctx, "FINAL_RESULT", to_json_bytes(final), self.model.model_version, parent=ctx["last"])
        return final
