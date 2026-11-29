"""Point d'entrée : python -m uvicorn backend.main:app --port 8000 (depuis la racine du dépôt)."""
import os
import tempfile

from traceability.storage import CaseStorage

from .app import create_app

if os.environ.get("NEUROTRACE_SIM") == "1":
    # Mode sans Fabric : client en mémoire et stockage temporaire (rien n'est conservé)
    from traceability.fake_client import FakeBlockchainClient
    app = create_app(client=FakeBlockchainClient(),
                     storage=CaseStorage(root=tempfile.mkdtemp(prefix="neurotrace_api_")))
else:
    app = create_app()
