import pytest

import infra.cache as cache_module
from infra.cache import LRUCache, RedisCache


class FakeRedis:
    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = value

    def scan_iter(self, match, count=None):
        return iter([k for k in self.store if k.startswith(match.rstrip("*"))])

    def delete(self, *keys):
        for k in keys:
            self.store.pop(k, None)


class BrokenRedis:
    def __getattr__(self, name):
        def fail(*a, **k):
            raise ConnectionError("redis went away")
        return fail


@pytest.fixture
def fake_redis(monkeypatch):
    client = FakeRedis()
    monkeypatch.setattr(cache_module, "redis_client", client)
    return client


def test_lru_evicts_least_recently_used():
    cache = LRUCache(maxsize=2)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.get("a")
    cache.set("c", 3)
    assert (cache.get("a"), cache.get("b"), cache.get("c")) == (1, None, 3)


def test_cached_values_are_isolated_from_callers():
    cache = LRUCache()
    value = {"chunks": [1]}
    cache.set("k", value)
    value["chunks"].append(2)
    cache.get("k")["chunks"].append(3)
    assert cache.get("k") == {"chunks": [1]}


def test_without_redis_the_empty_fallback_is_used():
    cache = RedisCache("t", fallback=LRUCache())
    cache.set("k", {"v": 1})
    assert cache.get("k") == {"v": 1}
    assert len(cache) == 1


def test_clear_empties_redis_namespace_and_fallback(fake_redis):
    fallback = LRUCache()
    fallback.set("old", 1)
    cache = RedisCache("query", fallback=fallback)
    cache.set("k", {"v": 1})
    fake_redis.store["embedding:x"] = "[1]"
    cache.clear()
    assert len(cache) == 0 and len(fallback) == 0
    assert list(fake_redis.store) == ["embedding:x"]


def test_redis_failure_falls_back_to_memory(monkeypatch):
    monkeypatch.setattr(cache_module, "_redis_down_until", 0.0)
    monkeypatch.setattr(cache_module, "redis_client", BrokenRedis())
    cache = RedisCache("t", fallback=LRUCache())
    cache.set("k", 1)
    assert cache.get("k") == 1


def test_unreachable_redis_costs_one_short_probe(monkeypatch):
    import socket
    import time
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    closed_port = s.getsockname()[1]
    s.close()
    monkeypatch.setattr(cache_module, "REDIS_PORT", closed_port)
    monkeypatch.setattr(cache_module, "redis_client", None)
    monkeypatch.setattr(cache_module, "_redis_down_until", 0.0)
    start = time.perf_counter()
    assert cache_module._get_redis_client() is None
    for _ in range(50):                       # every later lookup skips the probe
        assert cache_module._get_redis_client() is None
    assert time.perf_counter() - start < 1.5
