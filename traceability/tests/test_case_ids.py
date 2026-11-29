from traceability.case_ids import next_case_id
from traceability.storage import CaseStorage


def test_numerotation_sequentielle(tmp_path):
    storage = CaseStorage(root=tmp_path)
    assert next_case_id(storage) == "CASE_001"
    assert next_case_id(storage) == "CASE_002"


def test_ignore_les_identifiants_de_demonstration(tmp_path):
    (tmp_path / "CASE_1795728165").mkdir()      # dossier laissé par un script de démonstration
    assert next_case_id(CaseStorage(root=tmp_path)) == "CASE_001"
