"""Admin UI hardening: security headers, CSP nonces, no inline handlers, POST-only logout."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlencode

import pytest

from flaxon import Flaxon
from flaxon.admin import AdminDashboard
from flaxon.admin.security import DEFAULT_POLICY, AdminSecurityMiddleware, build_policy, csp_nonce
from flaxon.testing import TestClient

TEMPLATES = Path(__file__).resolve().parents[2] / "src" / "flaxon" / "admin" / "templates"
FORM = {"content-type": "application/x-www-form-urlencoded"}


class Account:
    items: ClassVar[dict[str, dict[str, str]]] = {"1": {"id": "1", "name": "Northwind"}}

    @classmethod
    async def get_instances(cls) -> list[dict[str, str]]:
        return list(cls.items.values())

    @classmethod
    async def get_instance(cls, object_id: object) -> dict[str, str] | None:
        return cls.items.get(str(object_id))


def _admin(**config: Any) -> tuple[Flaxon, AdminDashboard, dict[str, str]]:
    from flaxon.admin import AdminConfig

    app = Flaxon("admin-hardening", debug=True)
    admin = AdminDashboard(
        app,
        config=AdminConfig(**config),
        users=[{"username": "admin", "password": "Admin123!", "roles": ["administrator"]}],
    )
    admin.register(Account, name="account", fields=["id", "name"], list_display=["id", "name"])
    token = asyncio.run(admin.auth.login("admin", "Admin123!"))
    return app, admin, {"cookie": f"session_id={token}"}


async def _call(
    middleware: AdminSecurityMiddleware,
    path: str,
    *,
    headers: list[tuple[bytes, bytes]],
    scheme: str = "http",
) -> tuple[dict[str, str], str]:
    """Run one request through the middleware and return (response headers, nonce seen by the app)."""
    seen: dict[str, str] = {}
    sent: list[dict[str, Any]] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        seen["nonce"] = csp_nonce()
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": b""})

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    middleware.app = inner
    await middleware({"type": "http", "path": path, "scheme": scheme}, receive, send)
    start = next(m for m in sent if m["type"] == "http.response.start")
    return {k.decode(): v.decode() for k, v in start["headers"]}, seen.get("nonce", "")


def test_admin_responses_carry_hardening_headers_and_a_matching_nonce():
    app, _admin_dashboard, auth = _admin()
    client = TestClient(app)
    page = client.get("/admin/", headers=auth)
    assert page.status_code == 200
    policy = page.headers["content-security-policy"]
    nonce = re.search(r"'nonce-([^']+)'", policy)
    assert nonce, policy
    # every inline script/style in the rendered page carries this request's nonce
    inline = re.findall(r"<(?:script|style)(?![^>]*\bsrc=)([^>]*)>", page.text)
    assert inline
    assert all(f'nonce="{nonce.group(1)}"' in attrs for attrs in inline)
    assert "frame-ancestors 'none'" in policy
    assert "object-src 'none'" in policy
    assert "base-uri 'self'" in policy
    assert "form-action 'self'" in policy
    assert "'unsafe-inline'" not in policy
    assert page.headers["cache-control"] == "no-store"
    assert page.headers["referrer-policy"] == "same-origin"
    assert "camera=()" in page.headers["permissions-policy"]
    assert page.headers["cross-origin-opener-policy"] == "same-origin"


def test_each_request_gets_a_fresh_nonce():
    app, _admin_dashboard, auth = _admin()
    client = TestClient(app)
    first = client.get("/admin/", headers=auth).headers["content-security-policy"]
    second = client.get("/admin/", headers=auth).headers["content-security-policy"]
    assert first != second


def test_security_headers_can_be_disabled_and_the_policy_overridden():
    app, _d, auth = _admin(security_headers=False)
    assert "content-security-policy" not in TestClient(app).get("/admin/", headers=auth).headers
    app, _d, auth = _admin(content_security_policy="default-src 'none'; script-src 'nonce-{nonce}'")
    policy = TestClient(app).get("/admin/", headers=auth).headers["content-security-policy"]
    assert policy.startswith("default-src 'none'; script-src 'nonce-")
    assert "{nonce}" not in policy


def test_middleware_ignores_other_paths_and_never_overrides_a_view_header():
    mw = AdminSecurityMiddleware(None, prefix="/admin")
    other, nonce = asyncio.run(_call(mw, "/api/things", headers=[(b"content-type", b"text/html")]))
    assert "content-security-policy" not in other
    assert nonce == ""
    own = [
        (b"content-type", b"text/html"),
        (b"content-security-policy", b"default-src 'none'"),
        (b"cache-control", b"max-age=60"),
    ]
    kept, _ = asyncio.run(_call(mw, "/admin/x", headers=own))
    assert kept["content-security-policy"] == "default-src 'none'"
    assert kept["cache-control"] == "max-age=60"
    assert kept["referrer-policy"] == "same-origin"


def test_no_store_only_for_html_and_json_and_hsts_only_over_https():
    mw = AdminSecurityMiddleware(None, prefix="/admin")
    js, _ = asyncio.run(
        _call(mw, "/admin/extensions/bundle.js", headers=[(b"content-type", b"text/javascript")])
    )
    assert "cache-control" not in js
    api, _ = asyncio.run(_call(mw, "/admin/api", headers=[(b"content-type", b"application/json")]))
    assert api["cache-control"] == "no-store"
    assert "strict-transport-security" not in api
    secure, _ = asyncio.run(_call(mw, "/admin/", headers=[(b"content-type", b"text/html")], scheme="https"))
    assert "includeSubDomains" in secure["strict-transport-security"]


def test_build_policy_substitutes_the_nonce_everywhere():
    policy = build_policy("abc")
    assert "{nonce}" not in policy
    assert policy.count("'nonce-abc'") == DEFAULT_POLICY.count("{nonce}")


@pytest.mark.parametrize("path", sorted(TEMPLATES.rglob("*.html")), ids=lambda p: p.name)
def test_templates_have_no_inline_handlers_or_unnonced_inline_code(path: Path):
    source = path.read_text()
    assert not re.search(r"\son(?:click|change|submit|input|load|error|keydown|keyup|focus|blur)\s*=", source)
    for tag in re.findall(r"<(?:script|style)\b[^>]*>", source):
        assert "src=" in tag or "nonce=" in tag, f"{path.name}: {tag}"


def test_get_logout_does_not_end_the_session():
    app, _admin_dashboard, auth = _admin()
    client = TestClient(app)
    response = client.get("/admin/logout", headers=auth)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/"
    assert "set-cookie" not in response.headers
    assert client.get("/admin/", headers=auth).status_code == 200


def test_post_logout_requires_csrf_then_clears_the_session():
    app, admin, auth = _admin()
    client = TestClient(app)
    missing = client.post("/admin/logout", content=urlencode({}), headers={**auth, **FORM})
    assert missing.status_code == 403
    ok = client.post(
        "/admin/logout", content=urlencode({"_csrf": admin.csrf_token()}), headers={**auth, **FORM}
    )
    assert ok.status_code == 302
    assert ok.headers["location"] == "/admin/login"
    assert "session_id=" in ok.headers["set-cookie"]
    assert client.get("/admin/", headers=auth).status_code == 401


def test_rendered_logout_controls_are_post_forms_with_csrf():
    app, _admin_dashboard, auth = _admin()
    page = TestClient(app).get("/admin/", headers=auth).text
    forms = re.findall(r'<form method="post" action="/admin/logout"[^>]*>(.*?)</form>', page, re.S)
    assert forms
    assert all('name="_csrf"' in form for form in forms)
    assert not re.search(r'<a [^>]*href="[^"]*/logout"', page)
