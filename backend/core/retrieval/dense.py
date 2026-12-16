"""Dense (embedding-based) retrieval."""
from __future__ import annotations

import config
from core.embed.embedder import embed_query
from infra.vector_store import dense_search


def dense_retrieve(
    query: str,
    top_k: int = config.TOP_K_DENSE,
    metadata_filter: dict | None = None,
) -> list[dict]:
    return dense_search(embed_query(query), top_k=top_k, where=metadata_filter)
