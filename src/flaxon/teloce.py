"""Optional Teloce SPA integration for Flaxon applications."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import html
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from flaxon._imports import import_attribute
from flaxon.debugging.editor import EditorLink, resolve_editor
from flaxon.debugging.teloce import TeloceDebugger
from flaxon.development_typecheck import DevelopmentTypecheck
from flaxon.http import HTMLResponse, JSONResponse, Request, Response


@dataclass(frozen=True, slots=True)
class TeloceSource:
    """One application or module-owned Teloce source tree."""

    name: str
    directory: Path
    routes: dict[str, str] = field(default_factory=dict)


class Teloce:
    """Compile and serve one Teloce SPA from application and module sources."""

    def __init__(
        self,
        app: Any,
        *,
        ui_dir: str | Path = "ui",
        project_root: str | Path | None = None,
        build_dir: str | Path = ".flaxon/build",
        static_url: str = "/_flaxon",
        entry: str = "app.html",
        title: str | None = None,
        favicon: str | None = None,
        description: str | None = None,
        lang: str = "en",
        theme_color: str | None = None,
        stylesheets: list[str | dict[str, Any]] | None = None,
        scripts: list[str | dict[str, Any]] | None = None,
        options: dict[str, Any] | None = None,
        plugins: dict[str, Any] | None = None,
        typecheck: bool = False,
        editor: str | None = "vscode",
        editor_remote: str | None = None,
        editor_path_map: dict[str, str] | None = None,
        editor_configured: bool = False,
    ) -> None:
        self.app = app
        self.typecheck = typecheck
        self.editor_link: EditorLink = resolve_editor(
            editor,
            editor_remote=editor_remote,
            editor_path_map=editor_path_map,
            configured=editor_configured,
        )
        self.project_root = Path(project_root or Path.cwd()).resolve()
        output = Path(build_dir)
        self.build_dir = output.resolve() if output.is_absolute() else (self.project_root / output).resolve()
        self.static_url = "/" + static_url.strip("/")
        self.entry = entry.replace("\\", "/").lstrip("/")
        self.title = title or app.name
        if not isinstance(cast("object", lang), str) or not lang.strip():
            raise ValueError("lang must be a nonempty document language")
        self.lang = lang
        self.head_tags: list[str] = []
        if favicon is not None:
            self.head_tags.append(_resource_tag("link", {"rel": "icon", "href": favicon}))
        for name, value in (("description", description), ("theme-color", theme_color)):
            if value is not None:
                self.head_tags.append(f'<meta name="{name}" content="{html.escape(value, quote=True)}">')
        for resource in stylesheets or []:
            attributes = {"href": resource} if isinstance(resource, str) else dict(resource)
            self.head_tags.append(_resource_tag("link", {"rel": "stylesheet", **attributes}))
        for resource in scripts or []:
            attributes = {"src": resource} if isinstance(resource, str) else dict(resource)
            self.head_tags.append(_resource_tag("script", attributes))
        self.options = copy.deepcopy(options or {})
        if plugins is not None:
            self.options["plugins"] = copy.deepcopy(plugins)
        self.options["public_path"] = self.static_url + "/"
        self._configure_plugins(app)
        self.sources: list[TeloceSource] = []
        self.build_result: dict[str, Any] | None = None
        self.router_output: str | None = None
        self._building = False
        self._dev_revision = ""
        self._dev_lock = asyncio.Lock()
        self._ssr_renderer: Any = None
        self.debugger = TeloceDebugger(self)

        self.register_source("app", ui_dir)
        for source in getattr(app, "_teloce_ui_sources", []):
            self.register_source(source.name, source.directory, routes=source.routes)

        cache_control = "no-cache"
        app.mount_static(self.static_url, str(self.build_dir), cache_control=cache_control)
        app.on_startup(self.build)
        self.development_typecheck = DevelopmentTypecheck(self)
        self._register_typecheck_hooks()
        if app.debug:
            app.router.post("/__debug__/teloce/reload")(self.development_reload)

    def _register_typecheck_hooks(self) -> None:
        """Attach the development checker only when explicitly requested."""
        if self.typecheck:
            self.app.on_startup(self.development_typecheck.start)
            self.app.on_shutdown(self.development_typecheck.stop)

    def register_source(
        self,
        name: str,
        directory: str | Path,
        *,
        routes: dict[str, str] | None = None,
    ) -> None:
        """Register a UI root contributed by the app or a mounted module."""
        source_path = Path(directory)
        if not source_path.is_absolute():
            source_path = self.project_root / source_path
        source_path = source_path.resolve()
        try:
            source_path.relative_to(self.project_root)
        except ValueError as exc:
            raise ValueError("Teloce UI directories must stay inside project_root") from exc
        if any(source.name == name for source in self.sources):
            raise ValueError(f"Teloce UI source {name!r} is already registered")
        if any(source.directory == source_path for source in self.sources):
            raise ValueError(f"Teloce UI directory is already registered: {source_path}")
        self.sources.append(TeloceSource(name, source_path, dict(routes or {})))
        self.build_result = None

    def build(self) -> dict[str, Any]:
        """Build all registered sources and one shared client-side router."""
        if self._building:
            raise RuntimeError("A Teloce build is already running")
        self._capture_development_revision()
        self._building = True
        try:
            try:
                builder_type = import_attribute("teloce.build", "Builder")
                generate_spa_router = import_attribute("teloce.router", "generate_spa_router")
            except ImportError as exc:
                raise RuntimeError(
                    "Teloce support requires the optional dependency: pip install --upgrade flaxon teloce-py"
                ) from exc

            source_roots = self._source_roots()
            build_options = {
                "mode": "development" if self.app.debug else "production",
                "production": not self.app.debug,
                "dev": self.app.debug,
                "clean": True,
                "html_mode": True,
                "source_roots": source_roots,
                "source_maps": self.app.debug,
                "hash_assets": not self.app.debug,
                "extract_css": not self.app.debug,
                "spa": False,
                **self.options,
            }
            build_options.update(self._ssr_build_options())
            result = builder_type(build_options).build(self.project_root, self.build_dir)
            self._validate_plugin_build(result)
            if self._check_build_failure(result):
                return cast("dict[str, Any]", result)

            page_dirs: list[Path] = []
            route_overrides: dict[str, str] = {}
            for source in self.sources:
                relative_root = source.directory.relative_to(self.project_root)
                pages = self.build_dir / relative_root / "pages"
                if pages.is_dir() and any(pages.rglob("*.js")):
                    page_dirs.append(pages)
                    for filename, route in source.routes.items():
                        normalized_filename = filename.replace("\\", "/")
                        route_overrides[f"{pages.as_posix()}::{normalized_filename}"] = route

            self.router_output = None
            if page_dirs:
                router_path = self.build_dir / "router.js"
                generate_spa_router(
                    router_path,
                    page_dirs,
                    mode=self.options.get("spa_mode", "history"),
                    base=self.options.get("spa_base", "/"),
                    route_overrides=route_overrides,
                    minify=False,
                )
                if not self.app.debug and self.options.get("minify", True):
                    minify = import_attribute("minifyjs", "minify")

                    optimized = minify(
                        router_path.read_text(encoding="utf-8"),
                        compress=True,
                        mangle=True,
                        format="esm",
                        target=self.options.get("target") or "es2020",
                        source_name="router.js",
                    )
                    router_path.write_text(optimized.code, encoding="utf-8")
                self.router_output = router_path.relative_to(self.build_dir).as_posix()

            self._assert_entry_exists(self.entry)
            self.build_result = result
            self._ssr_renderer = None
            if self.app.debug:
                client = Path(__file__).parent / "debugging" / "teloce-client.js"
                (self.build_dir / "flaxon-debug.js").write_text(
                    client.read_text(encoding="utf-8"), encoding="utf-8"
                )
            return cast("dict[str, Any]", result)
        finally:
            self._building = False

    def _validate_plugin_build(self, result: dict[str, Any]) -> None:
        """Fail clearly when an older compiler silently ignores requested modules."""
        if result.get("failed"):
            return
        configured = self.options.get("plugins") or {}
        requested = {
            name
            for name, value in configured.items()
            if value is True or (isinstance(value, dict) and value.get("enabled") is not False)
        }
        emitted = set((result.get("plugins") or {}).get("enabled", []))
        if requested - emitted:
            raise RuntimeError("Upgrade teloce-py to a release supporting the requested first-party plugins")

    def _configure_plugins(self, app: Any) -> None:
        """Validate first-party options and mount an explicitly scoped PWA worker."""
        selected_plugins = self.options.get("plugins") or {}
        if not isinstance(selected_plugins, dict):
            raise ValueError("Teloce plugins must be an options dictionary")
        pwa = selected_plugins.get("pwa")
        if pwa is True:
            pwa = {}
            selected_plugins["pwa"] = pwa
        if isinstance(pwa, dict) and pwa.get("enabled") is not False:
            pwa.setdefault("workerURL", "/teloce-sw.js")
            pwa.setdefault("scope", "/")
            worker_url = urlsplit(pwa["workerURL"])
            if (
                worker_url.scheme
                or worker_url.netloc
                or worker_url.query
                or worker_url.fragment
                or not worker_url.path.startswith("/")
            ):
                raise ValueError("PWA workerURL must be an absolute same-origin URL path")
            app.router.get(worker_url.path)(self.service_worker)

    async def service_worker(self) -> Response:
        """Serve the optional worker at its registration path with explicit scope."""
        if self.build_result is None:
            await asyncio.to_thread(self.build)
        path = self.build_dir / "teloce-plugins/sw.js"
        if not path.is_file():
            raise RuntimeError("PWA requires a Teloce release supporting first-party plugins")
        scope = self.options["plugins"]["pwa"].get("scope", "/")
        return Response(
            path.read_bytes(),
            headers={
                "content-type": "application/javascript; charset=utf-8",
                "cache-control": "no-cache",
                "service-worker-allowed": scope,
            },
        )

    def _plugin_scripts(self, meta: dict[str, str]) -> tuple[str, str, str]:
        """Initialize enabled modules before component mount and attach router hooks."""
        descriptor = (self.build_result or {}).get("plugins")
        if not descriptor:
            return "", "", ""
        url = self.static_url + "/" + descriptor["entry"]
        return (
            f"import {{ installPlugins, connectPlugins }} from {json.dumps(url)};",
            "const plugins = await installPlugins(" + json.dumps(meta).replace("<", "\\u003c") + ");",
            "connectPlugins(plugins, window.__TELOCE_ROUTER__);",
        )

    def _capture_development_revision(self) -> None:
        """Record inputs before a development build, including failed attempts."""
        if self.app.debug:
            self._dev_revision = self._source_revision()

    def _source_revision(self) -> str:
        """Fingerprint registered UI inputs, excluding generated and dependency trees."""
        digest = hashlib.sha256()
        extensions = {".html", ".vel", ".ts", ".tsx", ".js", ".jsx", ".css", ".json"}
        for source in self.sources:
            for path in sorted(source.directory.rglob("*")):
                if any(part in {"node_modules", ".git", ".venv", "__pycache__"} for part in path.parts):
                    continue
                if path == self.build_dir or self.build_dir in path.parents:
                    continue
                if path.suffix not in extensions or not path.is_file():
                    continue
                try:
                    stat = path.stat()
                except FileNotFoundError:
                    continue
                digest.update(f"{path}:{stat.st_mtime_ns}:{stat.st_size}".encode())
        return digest.hexdigest()

    async def development_reload(self, request: Request) -> JSONResponse:
        """Rebuild changed UI inputs once; the development browser polls this endpoint."""
        self.debugger._authorize(request)
        async with self._dev_lock:
            revision = await asyncio.to_thread(self._source_revision)
            if revision != self._dev_revision:
                try:
                    await asyncio.to_thread(self.build)
                except Exception as error:
                    self._dev_revision = revision
                    self.debugger.record({"category": "compile", "message": str(error)})
                    self.build_result = {"failed": True}
            failed = bool(self.build_result and self.build_result.get("failed"))
            return JSONResponse(
                {"revision": self._dev_revision, "failed": failed},
                headers={"cache-control": "no-store"},
            )

    def render(
        self,
        entry: str | None = None,
        context: dict[str, Any] | None = None,
        *,
        title: str | None = None,
        meta: dict[str, str] | None = None,
        ssr: bool | None = None,
    ) -> HTMLResponse:
        """Render a client shell or explicitly selected SSR page with public props."""
        if self.build_result is None:
            self.build()
        assert self.build_result is not None
        if self.build_result.get("failed"):
            raise RuntimeError("Teloce compilation failed; inspect /__debug__ for component diagnostics")
        selected_entry = (entry or self.entry).replace("\\", "/").lstrip("/")
        output = self._entry_output(selected_entry)
        self._assert_entry_exists(selected_entry)
        payload = json.dumps(context or {}, ensure_ascii=False, default=str)
        payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
        rendered, payload, assets = self._server_content(output, context, payload, ssr)
        preloads = "\n  ".join(
            f'<link rel="modulepreload" href="{html.escape(self.static_url + "/" + asset, quote=True)}">'
            for asset in assets
        )
        app_url = f"{self.static_url}/{output}"
        debug_script = self._debug_client_script()
        configured_head = (self.options.get("plugins") or {}).get("head")
        defaults = (
            configured_head
            if isinstance(configured_head, dict) and configured_head.get("enabled") is not False
            else {}
        )
        combined_meta = {
            **{key: value for key, value in defaults.items() if key not in {"pages", "enabled"}},
            **(meta or {}),
        }
        aliases = {"ogTitle": "og:title", "ogDescription": "og:description", "ogImage": "og:image"}
        combined_meta = {aliases.get(key, key): value for key, value in combined_meta.items()}
        meta_tags = _page_meta(combined_meta)
        page_title = title or combined_meta.get("title") or self.title
        router_import = ""
        router_mount = ""
        if self.router_output:
            router_url = f"{self.static_url}/{self.router_output}"
            router_import = f"import router from {json.dumps(router_url)};"
            router_mount = (
                'const view = document.querySelector("[data-teloce-router-vie'
                'w], #router-view");if (view) router.mount(view, context);win'
                "dow.__TELOCE_ROUTER__ = router;document.addEventListener('cl"
                "ick', event => {const link = event.target.closest?.('a[data-"
                "teloce-link]');if (!link || link.hasAttribute('download') ||"
                " (link.target && link.target.toLowerCase() !== '_self') || e"
                "vent.defaultPrevented || event.button !== 0 || event.metaKey"
                " || event.ctrlKey || event.shiftKey || event.altKey) return;"
                "const url = new URL(link.href, location.href);if (url.origin"
                " !== location.origin || !['http:', 'https:'].includes(url.pr"
                "otocol)) return;if (url.pathname === location.pathname && ur"
                "l.search === location.search && url.hash) return;if (!router"
                ".resolve(url.pathname + url.search)) return;event.preventDef"
                "ault(); router.push(url.pathname + url.search + url.hash);})"
                ";"
            )
        aggregate_styles = sorted(self.build_dir.glob("styles*.css"))
        style_files = aggregate_styles or sorted(self.build_dir.rglob("*.css"))
        css_links = [
            f'<link rel="stylesheet" href="{self.static_url}/{path.relative_to(self.build_dir).as_posix()}">'
            for path in style_files
        ]
        css_link = "\n  ".join(css_links)
        head_tags = "\n  ".join(self.head_tags)
        plugin_import, plugin_mount, plugin_connect = self._plugin_scripts(combined_meta)
        descriptor = (self.build_result or {}).get("plugins") or {}
        if descriptor.get("pwa"):
            manifest_url = self.static_url + "/" + descriptor["pwa"]["manifest"]
            head_tags += f'<link rel="manifest" href="{html.escape(manifest_url, quote=True)}">'
        if "head" in descriptor.get("enabled", []):
            meta_tags = meta_tags.replace("<meta ", "<meta data-teloce-head ").replace(
                "<link ", "<link data-teloce-head "
            )
        document = f"""<!doctype html>
<html lang="{html.escape(self.lang, quote=True)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(page_title)}</title>
  {css_link}
  {preloads}
  {head_tags}
  {meta_tags}
</head>
<body>
  <div id="app"{' data-teloce-ssr="1"' if rendered is not None else ""}>{rendered or ""}</div>
  {debug_script}
  <script id="__FLAXON_TELOCE_DATA__" type="application/json">{payload}</script>
  <script type="module">
    import {{ mount{", hydrate" if rendered is not None else ""} }} from {json.dumps(app_url)};
    {router_import}
    {plugin_import}
    {plugin_mount}
    if (window.use && window.use.ready) {{
      try {{
        await window.use.ready;
      }} catch (error) {{
        console.error("Teloce-NPM packages did not load:", error);
      }}
    }}
    const context = JSON.parse(document.getElementById("__FLAXON_TELOCE_DATA__").textContent);
    window.__FLAXON_TELOCE__ = {"hydrate" if rendered is not None else "mount"}("#app", context);
    {router_mount}
    {plugin_connect}
  </script>
</body>
</html>"""
        return HTMLResponse(
            document,
            headers={"cache-control": "no-store" if self.app.debug else "no-cache"},
        )

    def _check_build_failure(self, result: Any) -> Any:
        if not result.get("failed"):
            return False
        if self._development_build_failure(result):
            return True
        details = "; ".join(f"{item.get('file')}: {item.get('error')}" for item in result.get("errors", []))
        raise RuntimeError(f"Teloce build failed: {details}")

    def _development_build_failure(self, result: Any) -> Any:
        if not self.app.debug:
            return False
        self._record_build_errors(result)
        return True

    def _source_roots(self) -> Any:
        missing = [str(source.directory) for source in self.sources if not source.directory.is_dir()]
        if missing:
            raise RuntimeError(f"Teloce UI directory does not exist: {missing[0]}")

        return [source.directory.relative_to(self.project_root).as_posix() for source in self.sources]

    def _write_debug_client(self) -> None:
        if self.app.debug:
            client = Path(__file__).parent / "debugging" / "teloce-client.js"
            destination = self.build_dir / "flaxon-debug.js"
            destination.write_text(client.read_text(encoding="utf-8"), encoding="utf-8")

    def _record_build_errors(self, result: dict[str, Any]) -> None:
        self.build_result = result
        for item in result.get("errors", []):
            component = str(item.get("file", ""))
            try:
                component = Path(component).relative_to(self.project_root).as_posix()
            except ValueError:
                component = ""
            self.debugger.record({
                **(item.get("diagnostic") or {}),
                "category": "compile",
                "component": component,
                "message": str(item.get("error", "Compilation failed")),
            })

    def _ssr_build_options(self) -> dict[str, Any]:
        if self.options.get("ssr") != "opt-in":
            return {}
        entries = self.options.get("ssr_entries", [self.entry])
        return {
            "ssr_entries": [
                self._resolve_entry(entry).relative_to(self.project_root).as_posix() for entry in entries
            ]
        }

    def _server_content(
        self, output: str, context: dict[str, Any] | None, payload: str, ssr: bool | None
    ) -> tuple[str | None, str, tuple[str, ...]]:
        enabled = self.options.get("ssr") in {True, "ast"} if ssr is None else ssr
        if not enabled:
            return None, payload, ()
        renderer_type = import_attribute("teloce.server", "Renderer")
        render_error_type = import_attribute("teloce.server", "SSRRenderError")
        if self._ssr_renderer is None:
            self._ssr_renderer = renderer_type(
                self.build_dir, cache_size=self.options.get("ssr_cache_size", 0)
            )
        try:
            result = self._ssr_renderer.render(output, context)
        except render_error_type as error:
            if self.app.debug:
                self.debugger.record(error.diagnostic)
            if self.options.get("ssr_fallback", "error") != "client":
                raise
            logging.getLogger("flaxon.teloce").warning(
                "SSR rendering failed; using configured client fallback: %s", error
            )
            return None, payload, ()
        return result.html, result.props_json, result.assets

    def _debug_client_script(self) -> str:
        if not self.app.debug:
            return ""
        resource = json.dumps(f"{self.static_url}/flaxon-debug.js")
        config = json.dumps({"token": self.debugger.token, "revision": self._dev_revision})
        return (
            f'<script type="module">import {{ installTeloceDebugger }} from {resource};'
            f"installTeloceDebugger({config});</script>"
        )

    def _entry_output(self, entry: str) -> str:
        source = self._resolve_entry(entry)
        relative = source.relative_to(self.project_root)
        return relative.with_suffix(".js").as_posix()

    def _assert_entry_exists(self, entry: str) -> None:
        output = self.build_dir / self._entry_output(entry)
        if not output.is_file():
            raise RuntimeError(f"Compiled Teloce entry does not exist: {output}")

    def _resolve_entry(self, entry: str) -> Path:
        candidates = []
        for source in self.sources:
            candidate = (source.directory / entry).resolve()
            try:
                candidate.relative_to(source.directory)
            except ValueError:
                continue
            candidates.append(candidate)
        match = next((candidate for candidate in candidates if candidate.is_file()), None)
        if match is None:
            raise RuntimeError(f"Teloce entry was not found in a registered UI source: {entry}")
        return match


def install_teloce(
    app: Any,
    **options: Any,
) -> Teloce:
    """Install one Teloce integration on an application."""
    existing = getattr(app, "teloce", None)
    if existing is not None:
        raise RuntimeError("Teloce is already configured for this application")
    # Remember whether the caller chose an editor, so Codespaces can tell an
    # explicit choice from the default preset it cannot open.
    options.setdefault("editor_configured", "editor" in options or "editor_remote" in options)
    integration = Teloce(app, **options)
    app.teloce = integration
    return integration


def _validate_resource_url(tag: str, attributes: dict[str, Any]) -> None:
    key = "src" if tag == "script" else "href"
    url = attributes.get(key)
    if not isinstance(url, str) or not url.strip():
        raise ValueError(f"{tag} requires a nonempty {key}")
    if any(ord(char) < 32 for char in url) or "\\" in url:
        raise ValueError("Resource URLs must not contain control characters or backslashes")
    if urlsplit(url).scheme.lower() not in {"", "http", "https"}:
        raise ValueError("Resource URLs must be relative, HTTP or HTTPS")


def _resource_tag(tag: str, attributes: dict[str, Any]) -> str:
    """Render explicitly supported resource attributes without accepting raw HTML."""
    allowed = (
        {"src", "type", "defer", "async", "integrity", "crossorigin", "referrerpolicy"}
        if tag == "script"
        else {"href", "rel", "type", "media", "integrity", "crossorigin", "referrerpolicy", "sizes"}
    )
    unknown = attributes.keys() - allowed
    if unknown:
        raise ValueError(f"Unsupported {tag} attributes: {', '.join(sorted(unknown))}")
    _validate_resource_url(tag, attributes)
    parts = []
    for name, value in attributes.items():
        if name in {"defer", "async"}:
            if not isinstance(value, bool):
                raise TypeError(f"{name} must be a boolean")
            if value:
                parts.append(name)
        elif value is not None:
            if not isinstance(value, str):
                raise TypeError(f"{name} must be a string")
            parts.append(f'{name}="{html.escape(value, quote=True)}"')
    opening = f"<{tag} {' '.join(parts)}>"
    return opening + ("</script>" if tag == "script" else "")


def _page_meta(meta: dict[str, str]) -> str:
    allowed = {
        "title",
        "description",
        "canonical",
        "og:title",
        "og:description",
        "og:image",
        "og:url",
        "og:type",
        "twitter:card",
    }
    if meta.keys() - allowed:
        raise ValueError("Unsupported page metadata")
    tags = []
    for name, value in meta.items():
        if not isinstance(value, str):
            raise TypeError("Page metadata values must be strings")
        if name == "title":
            continue
        if name in {"canonical", "og:image", "og:url"}:
            _validate_resource_url("link", {"href": value})
        if name == "canonical":
            tags.append(_resource_tag("link", {"rel": "canonical", "href": value}))
        else:
            key = "property" if name.startswith("og:") else "name"
            tags.append(f'<meta {key}="{name}" content="{html.escape(value, quote=True)}">')
    return "\n  ".join(tags)
