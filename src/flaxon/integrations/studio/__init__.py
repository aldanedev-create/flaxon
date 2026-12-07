"""Mount tortoise-orm-studio inside a Flaxon application.

Studio is a plain ASGI app, so it is attached with ``app.mount_asgi``. Two
Flaxon-specific problems are solved here:

* Flaxon keeps an isolated ``TortoiseContext`` per application. ``mount_asgi``
  skips Flaxon's middleware, so the context is bound around every call.
* Studio authenticates through Flaxon Admin's own session, so one staff login
  covers both ``/admin`` and ``/studio``.

Install the optional dependency with ``pip install "flaxon[studio]"``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from flaxon._imports import import_attribute
from flaxon.http.request import Request

__all__ = ["admin_session_auth", "mount_studio"]

DEFAULT_PERMISSION = "admin.superuser"
INTERNAL_APPS = ("flaxon_admin",)


class _AppPrefixes(set[str]):
    """A deny-list matching ``"<app>.<Model>"`` keys by app label.

    Studio checks ``key in deny_models`` lazily, so apps registered after this
    object is built (module ORM apps, the admin store app) are still covered.
    """

    def __init__(self, apps: tuple[str, ...], extra: Iterable[str] = ()) -> None:
        super().__init__(extra)
        self._apps = tuple(apps)

    def __contains__(self, key: object) -> bool:
        if super().__contains__(key):
            return True
        return isinstance(key, str) and key.split(".", 1)[0] in self._apps


def admin_session_auth(
    app: Any, permission: str = DEFAULT_PERMISSION, dashboard: Any = None
) -> Callable[[Any], Any]:
    """Build a Studio ``auth`` hook backed by Flaxon Admin's session.

    The hook accepts a request only when the Admin session cookie belongs to an
    active staff user holding ``permission``. The user name is stored in
    ``req.state["user"]`` so Studio's audit log records the real actor.
    """

    async def check(req: Any) -> bool:
        scope = req.raw
        if not isinstance(scope, dict):
            return False
        try:
            await dashboard._load_database()
            user = await dashboard.auth.current_user(Request(scope, None, app))
            if not await dashboard.auth.has_permission_async(user, permission):
                return False
        except Exception:  # unauthenticated, expired, inactive: all mean "no"
            return False
        req.state["user"] = getattr(user, "username", "staff")
        return True

    return check


def mount_studio(
    app: Any,
    *,
    prefix: str = "/studio",
    read_only: bool = True,
    auth: Callable[[Any], Any] | None = None,
    permission: str = DEFAULT_PERMISSION,
    dashboard: Any = None,
    hide_internal: bool = True,
    **studio_kwargs: Any,
) -> Any:
    """Mount Studio at ``prefix`` and return the ``Studio`` instance.

    ``read_only`` defaults to True. With no ``auth`` hook, Flaxon Admin's session
    is used: pass the dashboard returned by ``configure_admin(app)`` as
    ``dashboard`` (``app.admin`` is used when set). With neither, Studio keeps
    its own localhost-only default, which is allowed only while ``app.debug``;
    outside debug this raises rather than starting unauthenticated.
    ``studio_kwargs`` go straight to ``Studio``.
    """
    try:
        studio_class = import_attribute("tortoise_orm_studio", "Studio")
    except ImportError as exc:  # pragma: no cover - exercised without the extra
        raise RuntimeError('Studio is not installed. Run: pip install "flaxon[studio]"') from exc

    dashboard = dashboard or getattr(app, "admin", None)
    if auth is None and dashboard is not None:
        auth = admin_session_auth(app, permission, dashboard)
    if auth is None and not getattr(app, "debug", False):
        raise RuntimeError(
            "mount_studio needs authentication outside debug mode: "
            "pass dashboard=configure_admin(app) or auth=..."
        )
    if hide_internal:
        extra_denied = studio_kwargs.get("deny_models") or ()
        studio_kwargs["deny_models"] = _AppPrefixes(INTERNAL_APPS, extra_denied)
    secret = getattr(app.settings, "SECRET_KEY", None) or "flaxon-studio"
    studio_kwargs.setdefault("cursor_secret", str(secret))

    studio = studio_class(read_only=read_only, auth=auth, **studio_kwargs)
    inner = studio.asgi()  # no tortoise_config: Flaxon's Database owns initialisation

    async def bound(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            return
        with app.db.bind():
            await inner(scope, receive, send)

    app.mount_asgi(prefix, bound)
    app.studio = studio
    return studio
