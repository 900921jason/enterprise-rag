"""Pure-ASGI middlewares: request id + access log, and Redis rate limiting."""

import re
import secrets
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.errors import error_response
from app.core.logging import log, request_id_var
from app.core.redis import get_redis

_VALID_RID = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")


class RequestIdMiddleware:
    """Assigns every request an id (or accepts a well-formed X-Request-ID from
    the proxy), returns it in the response header and logs one JSON line."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        rid = incoming if _VALID_RID.match(incoming) else f"req_{secrets.token_hex(6)}"
        token = request_id_var.set(rid)
        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                message.setdefault("headers", [])
                message["headers"].append((b"x-request-id", rid.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            log.info(
                "http_request",
                method=scope["method"],
                path=scope["path"],
                status=status_code,
                duration_ms=round((time.perf_counter() - start) * 1000, 2),
                client=scope["client"][0] if scope.get("client") else None,
            )
            request_id_var.reset(token)


class RateLimitMiddleware:
    """Fixed-window limit per client IP (RATE_LIMIT_PER_MINUTE requests per
    minute) across all API routes, shared by every worker via Redis."""

    def __init__(self, app: ASGIApp, exempt_paths: tuple[str, ...] = ("/healthz",)):
        self.app = app
        self.exempt = exempt_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope["path"] in self.exempt:
            return await self.app(scope, receive, send)
        limit = get_settings().rate_limit_per_minute
        ip = scope["client"][0] if scope.get("client") else "unknown"
        window = int(time.time() // 60)
        key = f"ratelimit:{ip}:{window}"
        r = get_redis()
        async with r.pipeline(transaction=True) as p:
            p.incr(key)
            p.expire(key, 61)
            count, _ = await p.execute()
        if count > limit:
            retry = 60 - int(time.time()) % 60
            resp = error_response(
                429, "RATE_LIMITED", "Too many requests. Please slow down.", {"Retry-After": str(retry)}
            )
            return await resp(scope, receive, send)
        await self.app(scope, receive, send)
