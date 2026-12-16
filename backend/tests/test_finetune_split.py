import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "fine_tuned"
spec = importlib.util.spec_from_file_location("splitting", ROOT / "splitting.py")
splitting = importlib.util.module_from_spec(spec)
spec.loader.exec_module(splitting)


def test_no_document_is_shared_between_splits():
    records = [
        {"id": f"{d}-{i}", "metadata": {"source_file": f"C:\\docs\\Doc{d}.pdf"}}
        for d in range(60) for i in range(5 + d % 20)
    ]
    train, val, test = splitting.split_by_document(records)
    docs = [{splitting.source_document(r) for r in s} for s in (train, val, test)]
    assert not (docs[0] & docs[1] or docs[0] & docs[2] or docs[1] & docs[2])
    assert sorted(r["id"] for r in train + val + test) == sorted(r["id"] for r in records)
    assert 0.80 < len(train) / len(records) < 0.90
    assert val and test
    assert splitting.split_by_document(records)[2] == test


def test_fallback_groups_by_chunk():
    a = {"source_chunk_id": "c1"}
    assert splitting.source_document(a) == "chunk:c1"
    assert splitting.source_document({"metadata": {"source_file": "x/Guide.PDF"}}) == "guide.pdf"
