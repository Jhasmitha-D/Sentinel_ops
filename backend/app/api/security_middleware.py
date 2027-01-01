"""Cross-site request protection, security headers and safe handling of unexpected errors."""

import hmac
import logging
import secrets

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.security import CSRF_COOKIE, CSRF_HEADER

logger = logging.getLogger("sentinel.api")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none';",
}


class SecurityMiddleware:
    """Plain ASGI, so event streams pass through without buffering."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = get_settings()
        headers = Headers(scope=scope)
        csrf = Request(scope).cookies.get(CSRF_COOKIE, "")
        started = False

        async def send_secured(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                out = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    out[name] = value
                out.setdefault("Cache-Control", "no-store")
                if settings.is_production:
                    out["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
                if not csrf:
                    out.append("Set-Cookie", _csrf_cookie())
            await send(message)

        if scope["method"] not in SAFE_METHODS:
            origin = headers.get("origin")
            sent = headers.get(CSRF_HEADER, "")
            same_site = origin is None or origin in settings.origins
            if not (same_site and csrf and hmac.compare_digest(csrf.encode(), sent.encode())):
                refused = JSONResponse(
                    {"detail": "Cross-site check failed. Reload the page and try again."}, 403
                )
                await refused(scope, receive, send_secured)
                return
        try:
            await self.app(scope, receive, send_secured)
        except Exception as error:
            # The type and place only: a message could hold personal data.
            logger.error("Unhandled %s on %s %s", type(error).__name__, scope["method"], scope["path"])
            if settings.app_env == "development":
                logger.exception("Details, shown in development only")
            if started:
                raise
            await JSONResponse({"detail": "Something went wrong. Please try again."}, 500)(
                scope, receive, send_secured
            )


def _csrf_cookie() -> str:
    settings = get_settings()
    parts = [f"{CSRF_COOKIE}={secrets.token_urlsafe(32)}", "Path=/", "SameSite=Lax"]
    if settings.secure_cookies:
        parts.append("Secure")
    if settings.cookie_domain:
        parts.append(f"Domain={settings.cookie_domain}")
    return "; ".join(parts)
