"""
Embedding generation (OpenAI or Ollama, chosen by config.LLM_PROVIDER).

Vectors from different models are not comparable, so cache keys include the
provider and the model. There is deliberately no cross-provider fallback: it
would write incompatible vectors into the index.
"""
from __future__ import annotations

import threading

import httpx

import config
from infra.cache import embedding_cache

# OpenAI allows 2048 inputs and 300k tokens per request, and 8191 tokens per
# input. These character limits stay under that even at 2 characters per token.
_MAX_BATCH_ITEMS = 256
_MAX_BATCH_CHARS = 400_000
_MAX_INPUT_CHARS = 16_000

_client = None
_client_lock = threading.Lock()


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed texts, returning one vector per text in the same order."""
    vectors: dict[str, list[float]] = {}
    missing: list[str] = []
    for text in dict.fromkeys(texts):              # identical texts cost one call
        cached = embedding_cache.get(_cache_key(text))
        if isinstance(cached, list) and cached:
            vectors[text] = cached
        else:
            missing.append(text)

    for batch in _batches(missing):
        embedded = _embed(batch)
        _validate(batch, embedded)
        for text, vec in zip(batch, embedded, strict=True):
            embedding_cache.set(_cache_key(text), vec)
            vectors[text] = vec

    return [vectors[t] for t in texts]


def embed_query(text: str) -> list[float]:
    return embed_texts([text])[0]


def _cache_key(text: str) -> str:
    model = config.OPENAI_EMBED_MODEL if config.LLM_PROVIDER == "openai" else config.OLLAMA_EMBED_MODEL
    return f"{config.LLM_PROVIDER}:{model}:{text}"


def _batches(texts: list[str]):
    batch: list[str] = []
    size = 0
    for text in texts:
        length = min(len(text), _MAX_INPUT_CHARS)
        if batch and (len(batch) >= _MAX_BATCH_ITEMS or size + length > _MAX_BATCH_CHARS):
            yield batch
            batch, size = [], 0
        batch.append(text)
        size += length
    if batch:
        yield batch


def _validate(texts: list[str], vectors: list[list[float]]) -> None:
    if len(vectors) != len(texts):
        raise RuntimeError(f"Embedding provider returned {len(vectors)} vectors for {len(texts)} texts")
    if not vectors[0] or len({len(v) for v in vectors}) != 1:
        raise RuntimeError("Embedding provider returned empty or inconsistent vectors")


def _embed(texts: list[str]) -> list[list[float]]:
    clipped = [t[:_MAX_INPUT_CHARS] for t in texts]
    if config.LLM_PROVIDER == "openai":
        return _openai_embed(clipped)
    return _ollama_embed(clipped)


def _get_openai_client():
    global _client
    with _client_lock:
        if _client is None:
            import openai
            _client = openai.OpenAI(
                api_key=config.OPENAI_API_KEY,
                timeout=config.LLM_TIMEOUT_S,
                max_retries=4,                     # exponential backoff on 429/5xx
            )
        return _client


def _openai_embed(texts: list[str]) -> list[list[float]]:
    response = _get_openai_client().embeddings.create(model=config.OPENAI_EMBED_MODEL, input=texts)
    return [item.embedding for item in sorted(response.data, key=lambda d: d.index)]


def _ollama_embed(texts: list[str]) -> list[list[float]]:
    vectors = []
    with httpx.Client(timeout=60.0) as client:
        for text in texts:
            try:
                resp = client.post(
                    f"{config.OLLAMA_BASE_URL}/api/embeddings",
                    json={"model": config.OLLAMA_EMBED_MODEL, "prompt": text},
                )
                resp.raise_for_status()
                vectors.append(resp.json()["embedding"])
            except httpx.ConnectError as e:
                raise RuntimeError(
                    f"Ollama server is unreachable at {config.OLLAMA_BASE_URL}. Start Ollama first."
                ) from e
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:
                    raise RuntimeError(
                        f"Ollama embedding model '{config.OLLAMA_EMBED_MODEL}' not found. "
                        f"Run 'ollama pull {config.OLLAMA_EMBED_MODEL}' first."
                    ) from e
                raise RuntimeError(f"Ollama error (status {e.response.status_code}): {e.response.text}") from e
    return vectors
