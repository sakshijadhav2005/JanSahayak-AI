"""Rate limits, size limits and timeouts."""
import asyncio

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.limits import GLOBAL, LimitsMiddleware, Rule, SlidingWindow, client_ip


def _app(**settings) -> TestClient:
    app = FastAPI()

    @app.post("/api/v1/chat")
    def chat(body: dict) -> dict:
        return {"ok": True}

    @app.post("/api/v1/auth/login")
    def login() -> dict:
        return {"ok": True}

    @app.get("/api/v1/slow")
    async def slow() -> dict:
        await asyncio.sleep(2)
        return {"ok": True}

    @app.get("/api/v1/health")
    def health() -> dict:
        return {"ok": True}

    app.add_middleware(LimitsMiddleware, settings=Settings(**{"rate_limit_enabled": True, **settings}))
    return TestClient(app)


def test_sliding_window_allows_up_to_the_limit_then_reopens():
    w, r = SlidingWindow(), Rule("t", ("GET",), ("/",), 2, 10)
    assert w.hit(r, "a", now=0) == 0 and w.hit(r, "a", now=1) == 0
    assert w.hit(r, "a", now=2) == 8  # seconds until the first hit leaves the window
    assert w.hit(r, "b", now=2) == 0  # separate per client
    assert w.hit(r, "a", now=10.5) == 0


def test_window_stays_bounded():
    w, r = SlidingWindow(max_keys=3), Rule("t", ("GET",), ("/",), 5, 10)
    for i in range(10):
        w.hit(r, f"ip{i}", now=0)
    assert len(w._hits) == 3


def test_chat_limit_returns_429_with_retry_after():
    c = _app()
    for _ in range(20):
        assert c.post("/api/v1/chat", json={}).status_code == 200
    r = c.post("/api/v1/chat", json={})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    assert "Too many requests" in r.json()["detail"]
    assert c.get("/api/v1/health").status_code == 200  # other routes still work


def test_global_limit_applies_to_every_route():
    c = _app()
    for _ in range(GLOBAL.limit):
        c.get("/api/v1/health")
    assert c.get("/api/v1/health").status_code == 429


def test_limits_can_be_turned_off():
    c = _app(rate_limit_enabled=False)
    assert all(c.post("/api/v1/chat", json={}).status_code == 200 for _ in range(30))


def test_oversized_json_refused_before_reading():
    c = _app()
    r = c.post("/api/v1/chat", content=b"{" + b" " * 70_000 + b"}", headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_slow_request_times_out():
    c = _app(request_timeout_s=0.2)
    r = c.get("/api/v1/slow")
    assert r.status_code == 504


def test_forwarded_for_only_trusted_when_configured():
    scope = {"client": ("10.0.0.5", 1), "headers": [(b"x-forwarded-for", b"6.6.6.6, 203.0.113.9")]}
    assert client_ip(scope, 0) == "10.0.0.5"  # header ignored: could be forged
    assert client_ip(scope, 1) == "203.0.113.9"  # what our one proxy saw; "6.6.6.6" is client-supplied


class _BrokenRedis:
    """Stands in for a Redis client whose server is unreachable."""

    def __init__(self):
        self.calls = 0

    def register_script(self, _source):
        async def run(keys, args):
            self.calls += 1
            raise ConnectionError("connection refused")
        return run


def test_redis_window_counts_locally_while_redis_is_down():
    from app.core.limits import RedisWindow

    client = _BrokenRedis()
    w, r = RedisWindow(client), Rule("t", ("GET",), ("/",), 2, 10)
    results = [asyncio.run(w.hit(r, "a", now=n)) for n in (0, 1, 2)]
    assert results == [0, 0, 8]  # the local window still enforces the limit
    assert client.calls == 1  # and Redis isn't retried on every request while it's down


def test_middleware_awaits_a_shared_window():
    class Counting:
        def __init__(self):
            self.seen = []

        async def hit(self, rule, client, now=None):
            self.seen.append(rule.name)
            return 7 if rule.name == "chat" and self.seen.count("chat") > 1 else 0

    window = Counting()
    app = FastAPI()

    @app.post("/api/v1/chat")
    def chat(body: dict) -> dict:
        return {"ok": True}

    app.add_middleware(LimitsMiddleware, settings=Settings(rate_limit_enabled=True), window=window)
    c = TestClient(app)
    assert c.post("/api/v1/chat", json={}).status_code == 200
    second = c.post("/api/v1/chat", json={})
    assert second.status_code == 429 and second.headers["retry-after"] == "7"
    assert window.seen == ["chat", "api", "chat"]


def test_settings_pick_the_store():
    from app.core.limits import RedisWindow, make_window

    assert isinstance(make_window(Settings(rate_limit_redis_url="")), SlidingWindow)
    assert isinstance(make_window(Settings(rate_limit_redis_url="redis://localhost:6399/0")), RedisWindow)  # connects lazily


def test_redis_window_against_a_real_server():
    """Runs only when REDIS_TEST_URL points at a Redis you don't mind writing test keys to."""
    import os
    import uuid

    import pytest

    url = os.environ.get("REDIS_TEST_URL")
    if not url:
        pytest.skip("Set REDIS_TEST_URL to run against a real Redis.")
    from app.core.limits import RedisWindow

    async def run():
        a = RedisWindow.from_url(url)
        b = RedisWindow.from_url(url)  # a second worker
        a.prefix = b.prefix = f"jansahayak-test:{uuid.uuid4().hex}"
        r = Rule("t", ("GET",), ("/",), 3, 5)
        got = [await a.hit(r, "ip"), await b.hit(r, "ip"), await a.hit(r, "ip"), await b.hit(r, "ip")]
        assert got[:3] == [0, 0, 0] and 1 <= got[3] <= 5  # the two workers share one count
        assert await a.hit(r, "other-ip") == 0
        assert a._down_until == 0  # never fell back
        await a.client.aclose()
        await b.client.aclose()

    asyncio.run(run())
