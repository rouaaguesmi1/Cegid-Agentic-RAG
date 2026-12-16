from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

# Request Counts
rag_request_count = Counter(
    'rag_request_count_total',
    'Total number of RAG queries processed',
    ['endpoint', 'mode', 'status']
)

# Latency
rag_latency_seconds = Histogram(
    'rag_latency_seconds',
    'Latency of RAG requests in seconds',
    ['endpoint', 'mode'],
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 60.0, 120.0]
)

# Token Usage
rag_token_usage = Counter(
    'rag_token_usage_total',
    'Total tokens used by LLM',
    ['model']
)

# Queries that reached the engine, by the mode that actually ran. The HTTP
# middleware cannot know the mode, so rag_request_count_total does not carry it.
rag_queries = Counter(
    'rag_queries_total',
    'Queries answered by the engine (cache hits excluded)',
    ['mode', 'outcome']
)

# Live quality proxies. Precision and recall need ground truth: see eval/.
rag_grounding_score = Gauge(
    'rag_grounding_score',
    'Share of answer words found in the retrieved context, latest generation',
    ['mode']
)

rag_avg_similarity = Gauge(
    'rag_avg_similarity',
    'Average normalized relevance score of retrieved chunks, latest query',
    ['mode']
)

# Active Sessions
rag_active_sessions = Gauge(
    'rag_active_sessions',
    'Total number of active chat sessions'
)

# Documents Indexed
rag_docs_indexed = Gauge(
    'rag_docs_indexed_total',
    'Total number of chunks currently indexed'
)

rag_redis_up = Gauge(
    'rag_redis_up',
    'Whether Redis is reachable by the backend cache layer (1 = up, 0 = down)'
)

rag_redis_keys = Gauge(
    'rag_redis_keys',
    'Total Redis keys visible to the backend'
)

rag_mlflow_up = Gauge(
    'rag_mlflow_up',
    'Whether MLflow tracking is configured and reachable by the backend (1 = up, 0 = down)'
)

# Cache Hits
rag_cache_hits = Counter(
    'rag_cache_hits_total',
    'Total number of query cache hits',
    ['mode']
)

# Feedback
rag_feedback = Counter(
    'rag_feedback_total',
    'Total feedback ratings received',
    ['rating']
)

# Latency breakdown (in seconds)
rag_retrieval_latency = Histogram(
    'rag_retrieval_latency_seconds',
    'Latency of RAG document retrieval in seconds',
    ['mode'],
    buckets=[0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0]
)

rag_generation_latency = Histogram(
    'rag_generation_latency_seconds',
    'Latency of LLM response generation in seconds',
    ['mode'],
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 60.0, 120.0]
)

def record_rag_request(endpoint: str, mode: str, status: str, latency_s: float):
    rag_request_count.labels(endpoint=endpoint, mode=mode, status=status).inc()
    rag_latency_seconds.labels(endpoint=endpoint, mode=mode).observe(latency_s)

def record_token_usage(model: str, tokens: int):
    rag_token_usage.labels(model=model).inc(tokens)

def record_query(mode: str, not_found: bool):
    rag_queries.labels(mode=mode, outcome="not_found" if not_found else "answered").inc()

def record_quality_metrics(mode: str, grounding: float | None, similarity: float | None):
    """None means "not measurable for this query" and leaves the gauge unchanged."""
    if grounding is not None:
        rag_grounding_score.labels(mode=mode).set(grounding)
    if similarity is not None:
        rag_avg_similarity.labels(mode=mode).set(similarity)

def record_cache_hit(mode: str):
    rag_cache_hits.labels(mode=mode).inc()

def record_feedback(rating: str):
    rag_feedback.labels(rating=rating).inc()

def record_latency_breakdown(mode: str, retrieval_s: float, generation_s: float):
    rag_retrieval_latency.labels(mode=mode).observe(retrieval_s)
    rag_generation_latency.labels(mode=mode).observe(generation_s)

def set_active_sessions(count: int):
    rag_active_sessions.set(count)

def set_docs_indexed(count: int):
    rag_docs_indexed.set(count)

def set_redis_status(up: bool, keys: int = 0):
    rag_redis_up.set(1 if up else 0)
    rag_redis_keys.set(keys)

def set_mlflow_status(up: bool):
    rag_mlflow_up.set(1 if up else 0)
