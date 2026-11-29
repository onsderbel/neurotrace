"""Génération des identifiants de cas pseudonymisés : CASE_001, CASE_002..."""
import threading

from .storage import CASE_RE

_lock = threading.Lock()
MAX_SEQUENTIAL = 1_000_000   # au-delà : identifiants de démonstration (horodatage), ignorés


def next_case_id(storage, client=None) -> str:
    """Prochain identifiant libre, réservé en créant le dossier du cas."""
    with _lock:
        storage.root.mkdir(parents=True, exist_ok=True)
        numbers = [int(p.name[5:]) for p in storage.root.iterdir()
                   if p.is_dir() and CASE_RE.fullmatch(p.name) and int(p.name[5:]) < MAX_SEQUENTIAL]
        n = max(numbers, default=0) + 1
        while True:
            case_id = f"CASE_{n:03d}"
            if client is None or not client.get_case_history(case_id):
                (storage.root / case_id).mkdir(exist_ok=False)
                return case_id
            n += 1
