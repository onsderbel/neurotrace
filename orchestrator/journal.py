"""Journal des actions des agents.

Chaque action d'un agent ajoute une ligne : quel agent, quelle action, résultat, durée.
Le journal est recopié dans final_result.json : il est donc haché (SHA-256) et ancré sur
la blockchain avec le résultat final. Si quelqu'un modifie le journal après coup,
la vérification d'intégrité le détecte (MODIFICATION_DETECTED).

Comme pour les autres résumés, on n'y écrit jamais le nom du fichier d'origine.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

logger = logging.getLogger("neurotrace.orchestrator")

OK, ERROR, STOPPED = "OK", "ERROR", "STOPPED"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class ActionLog:
    def __init__(self, case_id: str):
        self.case_id = case_id
        self.entries: list[dict] = []

    def add(self, agent: str, action: str, status: str, detail: str, started: float | None = None) -> dict:
        entry = {
            "step": len(self.entries) + 1,
            "agent": agent,
            "action": action,
            "status": status,
            "detail": detail,
            "at": _now(),
            "duration_ms": None if started is None else round((time.perf_counter() - started) * 1000),
        }
        self.entries.append(entry)
        logger.info("[%s] %s.%s -> %s : %s", self.case_id, agent, action, status, detail)
        return entry

    def to_list(self) -> list[dict]:
        return [dict(e) for e in self.entries]
