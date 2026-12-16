"""
Caches: Redis when it is reachable, otherwise an in-process LRU.
  - query_cache:     question + everything that affects its answer → response
  - embedding_cache: text → embedding vector
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import socket
import threading
import time
from collections import OrderedDict
from typing import Any, Optional

_logger = logging.getLogger(__name__)

try:
    import redis
except ImportError:
    redis = None
    _logger.warning("Redis package not installed; using the in-memory cache.")

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
_RETRY_AFTER_S = 30.0        # when Redis is down, don't pay a connect timeout per lookup
_PROBE_TIMEOUT_S = 0.25

redis_client = None
_redis_lock = threading.Lock()
_redis_down_until = 0.0


def _get_redis_client():
    """Return a live client or None. Reconnects when Redis starts after the API."""
    global redis_client
    client = redis_client
    if client is not None:
        return client
    if redis is None or time.monotonic() < _redis_down_until:
        return None
    with _redis_lock:
        if redis_client is not None:
            return redis_client
        if time.monotonic() < _redis_down_until:
            return None
        # On Windows a refused local connection takes ~2 s, and redis-py retries
        # it: probe the port with a hard timeout first.
        try:
            with socket.create_connection((REDIS_HOST, REDIS_PORT), timeout=_PROBE_TIMEOUT_S):
                pass
        except OSError as e:
            _mark_redis_down(e)
            return None
        try:
            client = redis.Redis(
                host=REDIS_HOST, port=REDIS_PORT, db=0, decode_responses=True,
                socket_connect_timeout=0.5, socket_timeout=0.5)
            client.ping()
        except Exception as e:
            _mark_redis_down(e)
            return None
        redis_client = client
        return client


def _mark_redis_down(error: Exception) -> None:
    global redis_client, _redis_down_until
    redis_client = None
    _redis_down_until = time.monotonic() + _RETRY_AFTER_S
    _logger.debug("Redis unavailable, using the in-memory cache: %s", error)


def redis_status() -> dict:
    status = {"connected": False, "host": REDIS_HOST, "port": REDIS_PORT, "keys": 0}
    client = _get_redis_client()
    if client is None:
        return status
    try:
        keys, info = client.dbsize(), client.info()
    except Exception as e:
        _mark_redis_down(e)
        return status
    return {
        **status,
        "connected": True,
        "keys": keys,
        "used_memory_human": info.get("used_memory_human"),
        "connected_clients": info.get("connected_clients"),
        "uptime_in_seconds": info.get("uptime_in_seconds"),
    }


class CacheInterface:
    """Callers own what get() returns: changing it never changes the cache."""
    def get(self, text: str) -> Optional[Any]: raise NotImplementedError
    def set(self, text: str, value: Any) -> None: raise NotImplementedError
    def clear(self) -> None: raise NotImplementedError
    def __len__(self) -> int: raise NotImplementedError


class LRUCache(CacheInterface):
    def __init__(self, maxsize: int = 512):
        self._store: OrderedDict[str, Any] = OrderedDict()
        self._maxsize = maxsize
        self._lock = threading.Lock()

    @staticmethod
    def _key(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    def get(self, text: str) -> Optional[Any]:
        k = self._key(text)
        with self._lock:
            if k not in self._store:
                return None
            self._store.move_to_end(k)
            return copy.deepcopy(self._store[k])

    def set(self, text: str, value: Any) -> None:
        k, value = self._key(text), copy.deepcopy(value)
        with self._lock:
            self._store[k] = value
            self._store.move_to_end(k)
            if len(self._store) > self._maxsize:
                self._store.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def __len__(self) -> int:
        return len(self._store)


class RedisCache(CacheInterface):
    # An empty cache is falsy (__len__ == 0): always compare `fallback` with None.

    def __init__(self, namespace: str, ttl: int = 86400, fallback: CacheInterface | None = None):
        self.namespace = namespace
        self.ttl = ttl
        self.fallback = fallback

    def _key(self, text: str) -> str:
        return f"{self.namespace}:{hashlib.sha256(text.encode()).hexdigest()}"

    def get(self, text: str) -> Optional[Any]:
        client = _get_redis_client()
        if client is not None:
            try:
                val = client.get(self._key(text))
                return json.loads(val) if val is not None else None
            except Exception as e:
                _mark_redis_down(e)
        return self.fallback.get(text) if self.fallback is not None else None

    def set(self, text: str, value: Any) -> None:
        client = _get_redis_client()
        if client is not None:
            payload = json.dumps(value)
            try:
                client.setex(self._key(text), self.ttl, payload)
                return
            except Exception as e:
                _mark_redis_down(e)
        if self.fallback is not None:
            self.fallback.set(text, value)

    def clear(self) -> None:
        """Clear both stores: entries may have been written to either."""
        if self.fallback is not None:
            self.fallback.clear()
        client = _get_redis_client()
        if client is None:
            return
        try:
            batch = []
            for key in client.scan_iter(match=f"{self.namespace}:*", count=500):
                batch.append(key)
                if len(batch) >= 500:
                    client.delete(*batch)
                    batch = []
            if batch:
                client.delete(*batch)
        except Exception as e:
            _logger.warning("Could not clear Redis namespace %r: %s", self.namespace, e)
            _mark_redis_down(e)

    def __len__(self) -> int:
        client = _get_redis_client()
        if client is not None:
            try:
                return sum(1 for _ in client.scan_iter(match=f"{self.namespace}:*", count=500))
            except Exception as e:
                _mark_redis_down(e)
        return len(self.fallback) if self.fallback is not None else 0


query_cache = RedisCache(namespace="query", fallback=LRUCache(maxsize=256))
embedding_cache = RedisCache(namespace="embedding", fallback=LRUCache(maxsize=2048))
