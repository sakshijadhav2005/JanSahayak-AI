"""Rate limits, request size limits and request timeouts (guide section 16).

One pure ASGI middleware so the checks run before any route code or body parsing.
By default counters live in this process's memory, which is right for one server process.
With several workers or servers, set RATE_LIMIT_REDIS_URL so every process counts in one
Redis; otherwise each process counts separately and the real limit is N times higher.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import math
import threading
import time
import uuid
from collections import OrderedDict, deque
from dataclasses import dataclass

from app.core.config import Settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Rule:
    name: str
    methods: tuple[str, ...]
    path_prefixes: tuple[str, ...]
    limit: int
    window_s: int


API = "/api/v1"
# First matching rule wins; every API request also counts against "api".
RULES: tuple[Rule, ...] = (
    Rule("sign_in", ("POST",), (f"{API}/auth/login", f"{API}/auth/mfa/verify"), 30, 15 * 60),
    Rule("password_reset", ("POST",), (f"{API}/auth/password-reset/",), 10, 60 * 60),
    Rule("chat", ("POST",), (f"{API}/chat",), 20, 60),
    Rule("feedback", ("POST",), (f"{API}/feedback",), 20, 60 * 60),
    Rule("eligibility", ("POST",), (f"{API}/eligibility/",), 60, 60),
    Rule("alerts", ("PUT", "POST"), (f"{API}/alerts/",), 30, 60 * 60),
)
GLOBAL = Rule("api", ("GET", "POST", "PUT"), (API,), 300, 60)
UPLOAD_PATHS = (f"{API}/admin/sources",)
JSON_BODY_LIMIT = 64 * 1024


class SlidingWindow:
    """Timestamps per key, oldest first. Bounded: the least recently used keys are dropped."""

    def __init__(self, max_keys: int = 100_000):
        self._hits: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
        self._lock = threading.Lock()
        self.max_keys = max_keys

    def hit(self, rule: Rule, client: str, now: float | None = None) -> int:
        """Records a request. Returns 0 if allowed, else seconds until the next one would be."""
        now = time.monotonic() if now is None else now
        key = (rule.name, client)
        with self._lock:
            q = self._hits.pop(key, None) or deque()
            while q and q[0] <= now - rule.window_s:
                q.popleft()
            self._hits[key] = q  # most recently used last
            if len(q) >= rule.limit:
                return max(1, math.ceil(q[0] + rule.window_s - now))
            q.append(now)
            while len(self._hits) > self.max_keys:
                self._hits.popitem(last=False)
            return 0

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


# One atomic step per request: drop hits older than the window, then either refuse (returning the
# seconds until the oldest hit leaves) or record this hit. Uses Redis's clock, so servers with
# skewed clocks still agree.
_REDIS_SCRIPT = """
if redis.replicate_commands then redis.replicate_commands() end  -- Redis < 5 needs this before TIME + writes
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000
local window = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  return math.max(1, math.ceil(tonumber(oldest[2]) + window - now))
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('EXPIRE', KEYS[1], math.ceil(window) + 1)
return 0
"""


class RedisWindow:
    """The same sliding window, kept in Redis so every worker and server shares one count.

    If Redis can't be reached, this process counts on its own (and logs it) rather than letting
    every request through or refusing them all.
    """

    def __init__(self, client, prefix: str = "jansahayak:rl", fallback: SlidingWindow | None = None,
                 retry_after_s: float = 30.0):
        self.client = client
        self.prefix = prefix
        self.fallback = fallback or SlidingWindow()
        self.retry_after_s = retry_after_s
        self._down_until = 0.0
        self._script = client.register_script(_REDIS_SCRIPT)

    @classmethod
    def from_url(cls, url: str) -> "RedisWindow":
        import redis.asyncio as aioredis

        return cls(aioredis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5))

    async def hit(self, rule: Rule, client: str, now: float | None = None) -> int:
        mono = time.monotonic()
        if mono >= self._down_until:
            try:
                key = f"{self.prefix}:{rule.name}:{client}"
                return int(await self._script(keys=[key], args=[rule.window_s, rule.limit, uuid.uuid4().hex]))
            except Exception as e:  # noqa: BLE001 - any Redis failure means: count locally for a while
                log.error("Rate-limit store unavailable (%s); counting in this process for %ss.", e, self.retry_after_s)
                self._down_until = mono + self.retry_after_s
        return self.fallback.hit(rule, client, now)


def make_window(settings: Settings) -> SlidingWindow | RedisWindow:
    return RedisWindow.from_url(settings.rate_limit_redis_url) if settings.rate_limit_redis_url else SlidingWindow()


def client_ip(scope: dict, trusted_proxies: int) -> str:
    """The caller's address. Behind N trusted proxies, the Nth address from the right of
    X-Forwarded-For is the one our own proxy saw; anything further left can be forged."""
    if trusted_proxies > 0:
        for name, value in scope.get("headers", []):
            if name == b"x-forwarded-for":
                hops = [h.strip() for h in value.decode("latin-1").split(",") if h.strip()]
                if len(hops) >= trusted_proxies:
                    return hops[-trusted_proxies]
    client = scope.get("client")
    return client[0] if client else "unknown"


def match_rule(method: str, path: str) -> Rule | None:
    for r in RULES:
        if method in r.methods and path.startswith(r.path_prefixes):
            return r
    return None


async def _send_json(send, status: int, detail: str, headers: list[tuple[bytes, bytes]] | None = None) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                            *(headers or [])]})
    await send({"type": "http.response.body", "body": body})


class LimitsMiddleware:
    def __init__(self, app, settings: Settings, window: SlidingWindow | RedisWindow | None = None):
        self.app = app
        self.settings = settings
        self.window = window or make_window(settings)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith(API):
            return await self.app(scope, receive, send)
        method, path = scope["method"], scope["path"]

        # Size: refuse oversized bodies before reading them.
        length = next((v for k, v in scope.get("headers", []) if k == b"content-length"), None)
        limit = (self.settings.upload_max_mb * 1024 * 1024 + 64 * 1024) if path.startswith(UPLOAD_PATHS) else JSON_BODY_LIMIT
        if length is not None and length.isdigit() and int(length) > limit:
            return await _send_json(send, 413, "The request is too large.")

        if self.settings.rate_limit_enabled:
            ip = client_ip(scope, self.settings.trusted_proxies)
            for rule in (match_rule(method, path), GLOBAL):
                if rule is None:
                    continue
                wait = self.window.hit(rule, ip)
                if inspect.isawaitable(wait):
                    wait = await wait
                if wait:
                    log.warning("Rate limit %s hit by %s on %s", rule.name, ip, path)
                    return await _send_json(send, 429, f"Too many requests. Try again in {wait} seconds.",
                                            [(b"retry-after", str(wait).encode())])

        started = False

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await asyncio.wait_for(self.app(scope, receive, tracking_send), timeout=self.settings.request_timeout_s)
        except asyncio.TimeoutError:
            log.error("Request timed out after %ss: %s %s", self.settings.request_timeout_s, method, path)
            if not started:
                await _send_json(send, 504, "That took too long. Please try again.")
