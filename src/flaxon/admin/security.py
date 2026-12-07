"""Browser-facing security headers and per-request CSP nonces for the Admin UI.

The middleware only touches responses under the Admin URL prefix. It never replaces a header that a
view already set, so an application can still choose its own policy for a specific response.

The default Content-Security-Policy blocks inline script injection (inline scripts need the
per-request nonce), foreign script/frame/form/base targets and plugins. It still allows
``'unsafe-eval'`` because the bundled Alpine.js build evaluates expressions with ``Function``;
set ``AdminConfig(content_security_policy=...)`` to supply a stricter policy if you replace Alpine.
"""

from __future__ import annotations

import secrets
from contextvars import ContextVar
from typing import Any

__all__ = ["DEFAULT_POLICY", "AdminSecurityMiddleware", "build_policy", "csp_nonce"]

_NONCE: ContextVar[str] = ContextVar("flaxon_admin_csp_nonce", default="")

DEFAULT_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'nonce-{nonce}' 'unsafe-eval'; "
    "style-src 'self' 'nonce-{nonce}'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

_STATIC_HEADERS: dict[str, str] = {
    "referrer-policy": "same-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "cross-origin-opener-policy": "same-origin",
    "x-permitted-cross-domain-policies": "none",
}
_NO_STORE_TYPES = ("text/html", "application/json")
_HSTS = "max-age=31536000; includeSubDomains"


def csp_nonce() -> str:
    """Return the nonce for the request being rendered (empty outside an Admin request)."""
    return _NONCE.get()


def build_policy(nonce: str, policy: str | None = None) -> str:
    """Fill the ``{nonce}`` placeholder of ``policy`` (or the default policy)."""
    return (policy or DEFAULT_POLICY).replace("{nonce}", nonce)


class AdminSecurityMiddleware:
    """Add security headers to Admin responses and expose a nonce to templates."""

    def __init__(self, app: Any, *, prefix: str = "/admin", policy: str | None = None) -> None:
        self.app = app
        self.prefix = prefix.rstrip("/") or "/"
        self.policy = policy

    def _covers(self, path: str) -> bool:
        return path == self.prefix or path.startswith(f"{self.prefix}/")

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        """Wrap Admin HTTP requests; pass everything else straight through."""
        if scope.get("type") != "http" or not self._covers(str(scope.get("path", ""))):
            await self.app(scope, receive, send)
            return
        nonce = secrets.token_urlsafe(16)
        policy = build_policy(nonce, self.policy)
        secure = scope.get("scheme") == "https"

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers", []))
                by_name = {bytes(name).lower(): bytes(value) for name, value in headers}
                content_type = by_name.get(b"content-type", b"").decode("latin-1").lower()
                wanted = {"content-security-policy": policy, **_STATIC_HEADERS}
                if secure:
                    wanted["strict-transport-security"] = _HSTS
                if content_type.startswith(_NO_STORE_TYPES):
                    wanted["cache-control"] = "no-store"
                headers.extend(
                    (name.encode("latin-1"), value.encode("latin-1"))
                    for name, value in wanted.items()
                    if name.encode("latin-1") not in by_name
                )
                message = {**message, "headers": headers}
            await send(message)

        token = _NONCE.set(nonce)
        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            _NONCE.reset(token)
