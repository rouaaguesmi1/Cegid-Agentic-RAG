"""Isolate every test run from real data, real keys and the network.

Environment variables must be set before `config` is first imported, so this
runs at import time rather than inside a fixture.
"""
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="rag_tests_"))
os.environ.update({
    "RAG_DATA_DIR": str(_TMP / "data"),
    "MLFLOW_TRACKING_URI": f"sqlite:///{(_TMP / 'mlflow.db').as_posix()}",
    "MLFLOW_ARTIFACT_ROOT": str(_TMP / "mlruns"),
    "LLM_PROVIDER": "openai",
    "OPENAI_API_KEY": "test-key-not-real",
    "FALLBACK_TO_OLLAMA": "false",
    "FINE_TUNED_CEGID_ENABLED": "false",
    "ADMIN_USERNAMES": "admin",
    "REDIS_PORT": "1",          # nothing listens here: forces the in-memory cache
    "HF_HUB_OFFLINE": "1",
    "WARM_RERANKER": "false",
})

import config  # noqa: E402

assert str(config.DATA_DIR).startswith(str(_TMP.resolve())), "tests must not use real data"

import pytest  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _fresh_index():
    """Modules use different embedding sizes, and a collection is fixed to one."""
    yield
    from infra.vector_store import _get_client
    try:
        _get_client().delete_collection(config.COLLECTION_NAME)
    except Exception:  # noqa: S110 - the module never created it
        pass
