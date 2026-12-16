"""
Local MLflow run tracking.

Runs are written by one background thread so that tracking can neither slow down
nor break a request. Query text is never sent to MLflow.
"""
from __future__ import annotations

import importlib.util
import logging
import queue
import threading

import config

_logger = logging.getLogger(__name__)

# `mlflow` takes seconds to import, so it is loaded on first use.
HAS_MLFLOW = importlib.util.find_spec("mlflow") is not None
if not HAS_MLFLOW:
    _logger.warning("MLflow library not found. Run tracking will be bypassed.")

_lock = threading.Lock()
_configured = False
_worker: threading.Thread | None = None
_pending: queue.Queue[dict] = queue.Queue(maxsize=200)

_METRICS = (
    "retrieved_docs", "avg_similarity", "top_similarity", "grounding",
    "tokens_query", "tokens_context", "tokens_answer", "tokens_total", "cost",
    "retrieval_latency_ms", "generation_latency_ms", "total_latency_ms",
)


def _configure_mlflow():
    """Return the configured mlflow module."""
    global _configured
    import mlflow

    with _lock:
        if not _configured:
            mlflow.set_tracking_uri(config.MLFLOW_TRACKING_URI)
            mlflow.set_experiment(config.MLFLOW_EXPERIMENT_NAME)
            _configured = True
    return mlflow


def mlflow_status(include_runs: bool = False) -> dict:
    """Return lightweight MLflow tracking status for API and Prometheus health."""
    status = {
        "available": False,
        "tracking_uri": config.MLFLOW_TRACKING_URI,
        "experiment": config.MLFLOW_EXPERIMENT_NAME,
    }
    if not HAS_MLFLOW:
        return {**status, "error": "MLflow package is not installed"}
    try:
        mlflow = _configure_mlflow()
        experiment = mlflow.get_experiment_by_name(config.MLFLOW_EXPERIMENT_NAME)
        status["available"] = True
        status["experiment_id"] = experiment.experiment_id if experiment else None
        if include_runs and experiment:
            runs = mlflow.search_runs(
                experiment_ids=[experiment.experiment_id], output_format="list"
            )
            status["run_count"] = len(runs)
            if runs:
                status["latest_run_start_time"] = str(runs[0].info.start_time)
        return status
    except Exception as e:
        return {**status, "available": False, "error": str(e)}


def log_rag_run_to_mlflow(record: dict) -> None:
    """Queue one run for logging. Returns immediately; drops the run if overloaded."""
    if not HAS_MLFLOW:
        return
    _start_worker()
    try:
        _pending.put_nowait(record)
    except queue.Full:
        _logger.warning("MLflow queue is full; run dropped.")


def _start_worker() -> None:
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_drain, name="mlflow-logger", daemon=True)
            _worker.start()


def _drain() -> None:
    while True:
        record = _pending.get()
        try:
            _log_run(record)
        except Exception as e:
            _logger.warning("Failed to log run to MLflow: %s", e)
        finally:
            _pending.task_done()


def _log_run(record: dict) -> None:
    mlflow = _configure_mlflow()
    request_id = record.get("request_id", "")
    with mlflow.start_run(run_name=f"Query_{request_id[:8]}"):
        mlflow.set_tags({
            "request_id": request_id,
            "session_id": record.get("session_id", ""),
            "language": record.get("language", ""),
            "not_found": str(bool(record.get("not_found"))),
        })
        mlflow.log_params({
            "mode": record.get("mode", "unknown"),
            "model": record.get("model", "unknown"),
        })
        mlflow.log_metrics({
            key: float(record[key]) for key in _METRICS if record.get(key) is not None
        })
