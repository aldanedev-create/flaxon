"""Studio mounting: auth bridge, fail-closed behaviour, and ORM-context binding."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import pytest

pytest.importorskip("tortoise_orm_studio")

from tortoise_orm_studio import StudioRequest

from flaxon.integrations.studio import _AppPrefixes, admin_session_auth, mount_studio


def _req(scope: dict | None = None) -> StudioRequest:
    return StudioRequest(
        method="GET",
        path="/api/schema",
        query={},
        headers={},
        body=b"",
        client="127.0.0.1",
        raw={"type": "http", "method": "GET", "path": "/", "headers": [], **(scope or {})},
    )


class _Auth:
    """Stand-in for AdminDashboard.auth."""

    def __init__(self, user, allowed=True):
        self.user, self.allowed = user, allowed

    async def current_user(self, request):
        if self.user is None:
            raise RuntimeError("Authentication required")
        return self.user

    async def has_permission_async(self, user, permission):
        return self.allowed


def _dashboard(user, allowed=True):
    async def load():
        return None

    return SimpleNamespace(auth=_Auth(user, allowed), _load_database=load)


@pytest.mark.asyncio
async def test_superuser_session_is_accepted_and_recorded_as_actor():
    check = admin_session_auth(SimpleNamespace(), dashboard=_dashboard(SimpleNamespace(username="ada")))
    req = _req()
    assert await check(req) is True
    assert req.state["user"] == "ada"


@pytest.mark.asyncio
async def test_unauthenticated_request_is_rejected():
    assert await admin_session_auth(SimpleNamespace(), dashboard=_dashboard(None))(_req()) is False


@pytest.mark.asyncio
async def test_staff_without_superuser_permission_is_rejected():
    dash = _dashboard(SimpleNamespace(username="editor"), allowed=False)
    assert await admin_session_auth(SimpleNamespace(), dashboard=dash)(_req()) is False


@pytest.mark.asyncio
async def test_non_http_scope_is_rejected():
    req = _req()
    req.raw = None
    assert (
        await admin_session_auth(SimpleNamespace(), dashboard=_dashboard(SimpleNamespace(username="a")))(req)
        is False
    )


def test_internal_apps_are_hidden_by_app_label():
    deny = _AppPrefixes(("flaxon_admin",), {"models.Secret"})
    assert "flaxon_admin.AdminUser" in deny
    assert "models.Secret" in deny
    assert "models.ProjectNote" not in deny


def test_mount_without_auth_outside_debug_fails_closed():
    app = SimpleNamespace(debug=False, admin=None, settings=SimpleNamespace(SECRET_KEY="k"))
    with pytest.raises(RuntimeError, match="authentication"):
        mount_studio(app)


def test_mount_registers_asgi_app_and_binds_context():
    mounted, bound = [], []

    class _Db:
        @contextmanager
        def bind(self):
            bound.append("enter")
            try:
                yield
            finally:
                bound.append("exit")

    app = SimpleNamespace(
        debug=False,
        admin=None,
        db=_Db(),
        settings=SimpleNamespace(SECRET_KEY="k"),
        mount_asgi=lambda prefix, asgi: mounted.append((prefix, asgi)),
    )
    mount_studio(app, prefix="/studio", dashboard=_dashboard(None))
    assert mounted[0][0] == "/studio"
    assert app.studio.config.read_only is True

    async def run():
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/schema",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 1),
            "root_path": "",
        }
        await mounted[0][1](scope, receive, send)
        return sent

    import asyncio

    sent = asyncio.run(run())
    assert bound == ["enter", "exit"]  # the Tortoise context was bound around the call
    assert sent[0]["status"] == 401  # no admin session cookie -> rejected
