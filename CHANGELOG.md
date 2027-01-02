# Changelog

## Unreleased

- Added `flaxon mcp` (read-only MCP server) and `flaxon ai:install`.
- Fixed uploads: exactly `max_files` files are now accepted.
- The full-stack starter now includes tests, `requirements-dev.txt` and `pytest.ini`.
- Generated projects require Flaxon 0.4.0 or newer.
- Regenerated the AI docs (`llms.txt`, `llms-full.txt`, `AGENTS.md`, API reference) for 0.4.0.

## 0.4.0

### Type safety

- `mypy` with the strict `mypy.ini` now reports **no errors across the whole package** (it reported 997). `python scripts/typecheck.py` checks all of `src/flaxon`; `--core` runs the faster core subset.
- Fixed bugs found along the way:
  - `Unauthorized`, `TooManyRequests` and `ServiceUnavailable` raised `TypeError` when constructed; HTTP exceptions now accept `headers` and the application returns them (`WWW-Authenticate`, `Retry-After`).
  - `Request.client` did not exist, so the access and audit loggers failed for requests without `X-Forwarded-For`.
  - `Router.head()` and `Router.options()` were missing, so `RouteGroup.head()`/`.options()` failed.
  - `parse_date()` returned a `datetime` unchanged when given one.
  - `DecimalField` raised `TypeError` for `NaN`/`Infinity` instead of a validation error.
  - `FileUpload.cleanup()` never awaited `UploadedFile.close()`.
  - Admin legacy import called `_import_legacy_rows` with positional arguments for keyword-only parameters.
  - `Settings` evaluated `module.__file__` even when `BASE_DIR` was set.
  - The database health check always reported failure because it read attributes `DatabaseManager` does not have.
  - The Jinax sandbox now rejects `{**x}` explicitly; `AdminAuth.current_user` raises `Unauthorized` instead of returning `None`.
- API typing changes: `HTTPExceptionError(headers=...)`, `Router.head/options`, `Request.client`, `FileUpload`, and `DatabaseRepository.bulk_update` now return `list[dict | None]` to reflect missing rows.
- Added `flaxon._attrs.tag()` for attaching metadata to functions and classes in a type-checker-friendly way.

### Editor support

- README documents the Flaxon VS Code extension (route explorer, architecture graph, dashboard, Teloce UI support, completions) with screenshots.

### Admin UI hardening

- Admin responses now carry a Content-Security-Policy with a per-request nonce, plus Referrer-Policy, Permissions-Policy, Cross-Origin-Opener-Policy and `Cache-Control: no-store` for HTML/JSON (HSTS over https). Configure with `AdminConfig(security_headers=..., content_security_policy=...)`.
- Removed all inline event handlers and added nonces to inline scripts and styles so the policy can forbid inline injection. The policy still allows `'unsafe-eval'` for the bundled Alpine.js.
- **Behaviour change:** logging out now requires `POST /admin/logout` with a CSRF token. `GET /admin/logout` redirects to the dashboard without ending the session.
- Fixed bulk actions in the browser (a form field named `action` shadowed `form.action`) and the header search icon overlapping its placeholder.

### Data Studio integration

- Added `flaxon.integrations.studio.mount_studio` and the `flaxon[studio]` extra: mounts tortoise-orm-studio behind the Admin session (superusers), read-only by default, bound to the app's own Tortoise context.
- The `fullstack` starter now mounts Studio at `/studio` when `STUDIO_ENABLED` (defaults to debug).

### Phase 6 — Docs upgrade and AI docs

- **Docs restructured by intent:** `docs/tutorial-ladder.md` teaches five rungs (goal, code, run, check, recap) and `docs/cookbook.md` covers approve action, CSV import, revenue chart and custom field. Every Python block in both, plus the seven `docs/ai/recipes/`, is executed by `tests/docs/test_ai_docs.py` (docs-as-contract).
- **AI docs generated from code, CI-checked for drift:** `scripts/generate_ai_docs.py` emits `llms.txt` (index + verified key facts), version-stamped `llms-full.txt`, root `AGENTS.md` (setup, gates, conventions, never-do), `docs/ai/pitfalls.md` (8 do/don't rows, each checked against live code) and `docs/ai/api-reference.md` (from `__all__` + signatures + docstrings). `--check` fails on stale output; `.github/workflows/ai-docs.yml` runs it on every push/PR. Signatures are normalised so generation is deterministic.
- **Automated llms.txt agent check:** `scripts/check_llms_agent.py` holds 10 verifiable Flaxon tasks and an answer key. A fresh agent given **only** `llms.txt` initially scored **0/10** (0%); after the index carried the verified key facts inline it scored **10/10** (100%). Both numbers are reported honestly; the harness supports `--answers FILE` and `--self-test`.
- **Docs index test stays green:** every new Markdown page is linked from `docs/index.md`.

### Phase 5 — Teloce extension points

- **Admin extensions are installed packages, not forks.** A distribution named `flaxon-admin-*` exposes an `AdminExtension` in the `flaxon.admin` entry-point group; the dashboard discovers it, compiles its `.vel` components with `teloce-py` and registers its fields, cards, pages and tools. No Node.js, npm, bundler or CDN is involved at build or run time. Other entry points in the group are ignored with a warning, and `AdminConfig(enable_extensions=False, disabled_extensions=(...), extensions=[...])` controls discovery.
- **Four contribution points:** `TeloceField` (a normal `Field` plus a component and an HTML fallback), `TeloceCard` (data calculated in Python/SQL, rendered by a component), `ExtensionPage` (mounted through `add_view`, so permissions and CSRF still apply) and `Tool` (a dashboard shortcut). `model_registered()` lets an extension add per-model cards when resources are registered after startup.
- **Server-rendered first, enhanced in the browser.** Cards and pages are rendered on the server; every mount point carries escaped props. Components are served as same-origin ES modules from `<admin>/extensions/assets/<name>.js`, with an `ETag` and `304` support, only to signed-in users with `admin.view_dashboard`.
- **The example plugin is a real package.** `examples/flaxon_admin_rating` (`flaxon-admin-rating`) ships a 1–5 star `RatingField`, an average/distribution `RatingCard`, a `/admin/ratings` page, a dashboard tool and an `admin.view_ratings` permission, plus a runnable app. A test builds its wheel, installs it into a fresh venv and asserts the extension appears in the admin.
- **Docs:** `docs/guides/admin-extensions.md` (a custom field in ~20 lines, cards/pages/tools, packaging, limits), `docs/api/admin-extensions.md` generated from `__all__` + signatures + docstrings by `scripts/generate_admin_extension_docs.py --check`, and a real-browser test that logs in, checks the card, opens the page, clicks a star and submits the form with no console errors or external requests.
- **Known limit (documented):** Teloce's static renderer interpolates text and `v-for` but does not evaluate dynamic attribute bindings; form fields therefore render a plain fallback control until the component mounts.
- **Discovery and explicit `include` are idempotent:** an extension found via entry point and also listed in `AdminConfig(extensions=[...])` is registered once (name-deduplicated in `ExtensionRegistry.load`); a regression test covers the collision.

### Phase 4 — Filters, lenses, discovery and safety

- **Class-based filters** (`SelectFilter`, `BooleanFilter`, `DateRangeFilter`) render a filter panel and keep all state in the URL. ORM-backed admins filter in SQL (`_flaxon_filters` Q objects); legacy in-memory admins use `apply_python_filters`. Legacy `list_filter` is untouched.
- **Lenses** give a resource a named alternate index (`?lens=`) with its own query and columns; unknown names return 400.
- **Saved views** store a per-user query string and apply by redirect, so the URL stays canonical. Views are namespaced by username — one user cannot read or delete another's (IDOR tested).
- **Command palette** (`Ctrl`/`Cmd`+`K`) searches models and readable records via `/admin/search/palette`, never returning records denied by a `view` policy.
- **Duplicate record** (`POST /admin/<model>/<id>/duplicate`) copies a record with a fresh primary key behind CSRF and the `create` policy.
- **CSV import wizard**: column mapping (`mapping`), dry run (`dry_run`/`preview`) returning the mapped rows, per-row errors with rollback, and size/row caps (`import_max_rows`, `import_max_bytes`, 413 on breach). CSV export is formula-injection-safe.
- **Per-resource policies** (`view_any`, `view`, `create`, `update`, `delete`, `restore`, `force_delete`) are deny-only: unconfigured actions fall through to the permission layer, so a policy can only tighten access. Record-level `view` denial returns 403 on direct object access.
- **Impersonation** is opt-in (`AdminConfig(allow_impersonation=True)`), requires `admin.impersonate`, refuses superusers and self, is session-bound, shows a banner with one-click exit, and audits both start and stop.
- Guide: `docs/guides/admin-filters-and-safety.md` (every Python block executed by `tests/docs/test_admin_phase4_docs.py`). Real-browser test captures `assets/readme/admin-filters.png` and `assets/readme/admin-palette.png`.

### Phase 3 — Class-based admin actions

- **A reusable `Action` class** bundles a label, prompt fields, a confirmation message, a `single`/`bulk`/`standalone` scope, `can_run()` authorization, optional background execution, one of four result types (`message`, `redirect`, `download`, `danger`) and a full immutable audit-log entry. `dashboard.register_action(action, model=...)` is additive: legacy `register(..., actions={...})` callables and CMS `ContentType.register_action` are untouched.
- **Two shipped examples:** `ApproveOrders` (bulk) reports failures per record; `ExportCsv` downloads injection-safe CSV (formula prefixes are escaped). Both work end to end behind CSRF protection, with unauthorized users getting 403 and no side effects.
- **Safety:** bulk size is capped by `AdminConfig(action_bulk_limit=...)`, prompt values are validated before any work, and background actions are enqueued onto the existing durable job system (`dashboard.run_action_job`). Mutation checks confirm the authorization, bulk-cap and CSV-escaping tests fail when those guards are removed.
- The bulk-action dropdown now shows each action's human-readable label and uses its `confirmation` text in the browser dialog.
- Guide: `docs/guides/admin-actions.md`; every Python block is executed by `tests/docs/test_admin_actions_docs.py`. A real-browser test captures `assets/readme/admin-actions.png`.

### Phase 2 — Metrics and dashboard cards

- **Five SQL-backed metric cards:** `Value`, `Trend`, `Partition`, `Progress` and `Table`. Each class implements `calculate(request)` (aggregated in SQL with Tortoise `count`/`annotate`/`group_by`, never a Python row loop) and `render()` (inline SVG). A row-count test proves query count stays constant as rows grow; a mutation check confirms the SQL-aggregate assertion fails if computation is replaced by a Python loop.
- **Ranges:** `30d`, `60d`, `mtd`, `qtd`, `ytd` and `custom` resolve to concrete UTC bounds.
- **TTL caching with invalidation:** `cached_calculate()` caches for `ttl` seconds (default 60); `dashboard.invalidate_metrics(prefix=None)` refreshes cards. Invalidation and expiry are tested with an injectable clock.
- **Placement and authorization:** `dashboard.register_metric(metric, placement="dashboard" | "<model>")` places a card on the index or a model's change list. Every card defaults to `admin.view_dashboard` and is hidden (with no calculation) for unauthorized users.
- **Charts are offline and accessible:** inline SVG uses `currentColor` for theme awareness, contains no scripts or remote URLs, and carries `role="img"`, `<title>` and `<desc>`. All five render from real seeded data under Playwright against a running uvicorn server; the screenshot in `assets/readme/admin-metrics.png` is captured from that app.
- Guide: `docs/guides/admin-metrics.md`; every Python block is executed by `tests/docs/test_admin_metrics_docs.py`.

### Phase 1 — declarative Resource and Field API

- **A model becomes a full admin in under ten lines.** `class CustomerResource(Resource): model = Customer; fields = [Text("name").searchable(), Email("email")]` registered with `dashboard.register(CustomerResource)` produces the same routes and options as the legacy `register(Model, **options)` call. The legacy API and `ContentType.register_action` are untouched.
- **24 field types** (`Text`, `Textarea`, `Number`, `Boolean`, `Select`, `Badge`, `Date`, `DateTime`, `Email`, `URL`, `Password`, `Image`, `File`, `Markdown`, `Code`, `JSON`, `KeyValue`, `Tags`, `Slug`, `Color`, `Currency`, `BelongsTo`, `HasMany`, `ManyToMany`) with fluent `sortable()`, `searchable()`, `filterable()`, `readonly()`, `rules()`, `help()`, `show_on_index/detail/form()` and `depends_on()` options.
- **Server-side validation reuses `flaxon.validation`** field objects, so admin rules and API rules behave identically. Output is HTML-escaped; Markdown is sanitized with Flaxon's existing `Sanitizer`.
- Relations shown on the index are loaded with `select_related`/`prefetch_related`; a query-count test proves the statement count stays bounded. Form labels, help text and `depends_on` controls are keyboard accessible (verified in a real browser).
- Guide: `docs/guides/admin-resources.md`; every Python block is executed by `tests/docs/test_admin_resources_docs.py`.

### Phase 0 — production audit and offline admin assets

- **The admin no longer loads assets from CDNs.** `base.html`, `cms.html` and `login.html` used the Tailwind Play CDN, Font Awesome (cdnjs) and Google Fonts. They now ship pinned, locally vendored copies under `src/flaxon/admin/static/admin/vendor/` with a `MANIFEST.json` (npm integrity + SHA-256 + license) per package. `scripts/vendor_admin_assets.py` rebuilds them (`--check` verifies every hash). The audit is in `docs/internal/production-audit.md`.
- **Security/correctness fixes from the audit**, each with a regression test that was confirmed to fail before the fix: the distributed rate limiter now requests an atomic Redis transaction; `FileUpload` enforces its `max_size`/`max_files` caps and `ImageValidator` rejects SVG by default (`allow_svg=True` opts in); static reads and sync tasks no longer block the event loop; log formatters redact secrets/PII; `timeout_graceful_shutdown` reaches uvicorn; worker shutdown drains in-flight tasks; `Stream.json_lines`/`sse` build valid responses; a `trusted_proxy_count` option makes proxy-IP selection position-based rather than spoofable.
- Decorative Font Awesome icons in admin templates are now `aria-hidden="true"`, so vendoring the icon CSS does not change buttons' accessible names.
- Audit items deliberately deferred (documented, not claimed fixed): app-wide CSRF defaults, task idempotency, health/metrics default wiring, and streaming admin exports.

### WebSocket production hardening

- **`flaxon[standard]` could not serve WebSockets.** Plain Uvicorn has no WebSocket implementation, so every handshake got HTTP 404. `standard`, `fullstack` and `server` now include `websockets`.
- **Token expiry is enforced.** `WebSocketAuth` accepted expired tokens forever. It now rejects expired tokens, tokens without a numeric `exp`, and non-ASCII signatures (which raised instead of failing). New options: `leeway` and `allow_query_token`; `Bearer` is matched case-insensitively.
- **Add `WebSocketOriginMiddleware`** to block cross-site WebSocket hijacking (opt-in; see the WebSocket guide).
- **Connections no longer leak.** A socket is now always removed from the manager and its rooms when its handler ends, returns, fails, or the peer vanishes. `close()` no longer raises when the peer is already gone, and empty rooms are deleted (leaving or joining unknown rooms used to grow `rooms` without bound).
- **One bad client no longer breaks a broadcast.** A dead peer used to abort delivery to the rest of the room and raise into the *sender*; slow peers were served one after another. Broadcasts are now concurrent and isolated, and a failing or slow peer (`send_timeout`, default 10 s) is dropped with close code 1013.
- **Multi-worker rooms are reliable.** A failing socket used to kill a room's cross-worker listener silently, rooms joined after `configure_broadcaster` were never subscribed, and a message sent right after joining could be dropped before the subscription existed. Local clients now receive messages directly, other workers deliver them once, a lost subscription is re-established with backoff, and a broadcaster outage degrades instead of crashing the sender. **Deploy all workers together:** published messages now carry an origin marker.
- **`RedisBroadcaster`:** channels are prefixed (`flaxon:ws:`, set `prefix=""` for the old bare names), values round-trip with their type (the string `"123"` no longer arrives as the number 123), connections are health-checked, and `close()` releases the clients. `MemoryBroadcaster` queues are bounded.
- **Accurate close codes.** Errors raised in a handler were all reported as `4404 "route not found"`. They are now `4000 + HTTP status` (4401, 4403, ...); invalid JSON is 1007, a binary frame where text was expected is 1003 (it used to become an empty string), and unhandled errors are logged server-side with 1011.
- **New:** `WebSocketManager(max_connections=..., send_timeout=...)`, `manager.close_all()` (run on shutdown with close code 1001), `accept(subprotocol=, headers=)`, `receive_bytes()`, `WebSocket.close_code`, and `send_*` raises `WebSocketDisconnect` on a closed connection.
- **Fix the documented APIs.** `WebSocketEvents` and `Heartbeat` could not be imported as the guide shows, `WebSocketEvents.run()` could not iterate the socket, event handlers had to accept an argument the docs omit, and `Heartbeat` never recorded `"pong"` replies, so healthy clients were dropped. A heartbeat timeout now closes with 4408 instead of 1000, so clients reconnect. `Message.from_raw` now understands real `websocket.receive` messages.

### Offline interactive docs

- `/docs` and `/redoc` now serve pinned copies of Swagger UI (5.35.0) and ReDoc (2.5.4) that ship with Flaxon, instead of loading `unpkg.com/swagger-ui-dist@5` and `cdn.redoc.ly/redoc/latest` (unpinned third-party scripts that needed internet access). Both pages work fully offline, verified in a real browser with every external request blocked.
- The files are served next to their page: `/docs/assets/<version>/swagger-ui.css` and `swagger-ui-bundle.js`, and `/redoc/redoc.standalone.js`. They use immutable caching, an `ETag` and `304` support, stay public when `docs_guard` protects the pages, and are hidden from the OpenAPI document.
- `enable_openapi(swagger_asset_url=..., redoc_asset_url=...)` now default to `None`, meaning "use the bundled copy". Passing a URL keeps the previous behavior, so existing overrides keep working.
- Swagger UI's online validator is now switched off (`validatorUrl: null`), because its built-in default points at a third-party service.
- Licenses and notices ship with the bundles (Apache-2.0 for Swagger UI, MIT for ReDoc, plus the libraries inside them such as React and DOMPurify), with a `MANIFEST.json` per bundle recording the npm source, the npm integrity hash and each file's SHA-256.
- Add `scripts/vendor_docs_assets.py` to upgrade a bundle (`redoc|swagger-ui --version X.Y.Z`, verified against npm's integrity hash) or verify all of them (`--check`). Tests fail if a vendored file changes without its manifest, and cover what the script refuses (a tampered tarball, a foreign host, unsupported versions).
- The release check (`scripts/verify_wheel.py`) now requires both bundles and the new starter templates in the wheel.
- Installed size grows by about 820 KB compressed (3.1 MB unpacked).
- Not changed: ReDoc's footer still requests one decorative logo from Redocly's CDN; the page renders without it. See `docs/guides/openapi.md`.

### Fixes

- `flaxon generate controller` produced a `/{id:int}` route that never matched (always 404). It now uses `/<int:id>`.
- `flaxon generate model` produced a file that crashed on import. It now generates a Tortoise ORM model. It also refuses to overwrite an existing file, like the other generators.
- `flaxon generate schema` used field types that do not exist (`Email`, `Integer`); it now uses `EmailField` and `IntField`.
- `flaxon generate task` now writes `NAME_task.py` like the other generators instead of `NAME.py`.
- The `basic` starter now enables the interactive docs (`/docs`, `/redoc`) and no longer defines its own `/health`, which logged a route-collision warning on every start.
- `CHANGELOG.md` headings now use real release versions, `SECURITY.md` lists the versions that exist, and a test-ID that differed between pytest-xdist workers is now deterministic.

### Documentation

- The README now follows a tutorial flow: key features, requirements, a backend/API path (create, run, check, interactive and alternative docs, an example upgrade, a recap) and a full-stack path, with screenshots. It also gains Performance and Dependencies sections. A test runs its code and checks its links, commands, templates, extras and dependency claims.

### Project templates

- `flaxon new` now offers `api` (modular JSON API), `api-db` (API with ORM and migrations) and `web` (server-rendered Jinax site) alongside `basic` and the default `fullstack`. Each generated project includes its own tests. Run `flaxon new --list-templates` to compare them; see `docs/guides/project-templates.md`.
- Add `orm`, `teloce`, `typecheck` and `fullstack` extras and put `python-dotenv` in `standard`, so projects can declare exactly what they need. Core dependencies are unchanged in this release.
- Add `httpx`, `fastmcp` and `pytest-benchmark` to the `dev` extra; the test suite already required them.

- Generated full-stack and basic starters use `requirements.txt` with `pip install -r requirements.txt`; legacy projects with `pyproject.toml` still support environment recovery.

### Recoverable project creation

- Separate virtual-environment creation from bundled-pip setup, report each phase and elapsed progress, and allow configurable per-phase timeouts. Add `flaxon new PATH --resume-venv` without rewriting project files; stop owned setup processes on timeout or cancellation.
- Print next steps using the project interpreter directly, raise starter dependency minimums to 0.3.0, and disable automatic checker startup in generated full-stack apps.

### Manual type checking by default

- Starting the development server no longer starts the Teloce type checker by default. Use `python management.py typecheck` explicitly; `app.use_teloce(typecheck=True)` remains an opt-in watcher. Existing 0.3.0 applications can disable the watcher with `typecheck=False`. Compilation and asset reload remain enabled.



## [0.3.2]

- Log expected route overlaps at DEBUG when specificity determines the winner. Keep WARNING for equal-specificity conflicts resolved by registration order, including duplicate dynamic routes. Avoid false collisions for distinct trailing-slash paths and static paths that do not match a converter. Route selection is unchanged.

- fix the endless infinite refresh of pages and did redesing of debugger that regards teloce browser errors. 

### Production starter build

- Add `python management.py build` for production Teloce/MinifyJS assets, including mounted module UI, without database or Admin initialization. Build failures stop deployment.

### Security: declared Pydantic responses

- Validate and filter annotated Pydantic HTTP responses, including returned dictionaries, subclass instances, nested models, and model containers. Explicit responses bypass filtering. Invalid output returns 500.

## [0.3.0]

### Added
- `python management.py typecheck` type-checks TypeScript in Teloce components and template expressions through pytscheck (`pip install "flaxon[typecheck]"`; requires a Teloce release that includes `teloce typecheck`).
- Teloce AST SSR with explicit public props, hydration, metadata, asset preloads and configurable rendering fallback/cache.
- Development browser overlay and dashboard reports for compiler, SSR, runtime, hydration and API failures, with bounded source mapping.
- Scoped-CSS SSR example and documentation; production debugger absence and real-browser regression checks.

### Fixed
- Let `setup-admin` and `createsuperuser` accept nonempty passwords up to 128 characters; recommend stronger passwords without blocking production setup and stay quiet in development.
- Escape untrusted error fields in the dashboard and correlate validated request IDs without overwriting independent server errors.

- Complete the configured Ruff cleanup and reduce the active lint baseline to zero. Keep all configured rules enabled, with documented local exceptions for established positional APIs and explicit trusted boundaries.
- Split Admin, CMS, ORM adapters, GraphQL, OpenAPI, module mounting, and management commands into focused helpers; retain lazy optional imports.
- Validate SQL identifiers before composing database statements; restrict task pickle loading by default. Application-defined pickle classes require `from_pickle(data, trusted=True)` and authenticated, trusted payloads.
- Fix synchronous cache writes/invalidation and keep notification delivery tasks referenced until completion.

- Reduce Ruff findings from 3,442 to 2,973 without disabling rules; document cache, dependency, task, and logging APIs and tighten the per-file/rule CI budget.
- Isolate request, logging, task, and dependency context values across concurrent tasks; copy logging configuration handlers and repair rotating file handler options. Add regression tests and expand strict typing checks to 15 core modules.

- Index dynamic HTTP candidates by their full literal prefix and cache route specificity, preserving typed converters, method fallback, mounted routes, and registration-order ties.
- Log task signal and worker failures; use bounded worker retry delays; propagate S3 access/backend errors instead of reporting missing objects.
- Narrow request decoding, annotation resolution, persisted-query, and WebSocket token error boundaries.
- Fix mypy source-package discovery, check 11 core modules, consolidate tool configuration, and add a per-file/rule lint budget in CI. See [quality audit](docs/quality-audit.md) for remaining debt and route-only measurements.

- Release readiness: preserve environment secret strings, repair version/changelog/artifact/tag tooling, support prerelease versions, verify installed wheels, and make CDN browser tests reproducible.

- Use browser-safe orjson encoding by default; add explicit legacy response and settings modes. See [migration rules](docs/guides/json-serialization.md).
- Parse request headers, cookies, and query parameters lazily.
- Prepare dependency names once and order route candidates during registration.
- Fix dynamic method fallback when a static path exists for another method.

- Avoid session storage and cookies for untouched requests; prepare endpoint arguments at registration while resolving dependencies per request.
- Infer and validate scalar query parameters, returning 422 for invalid input and documenting them in OpenAPI.
- Replace custom JWT signing with PyJWT, require expiry and support configured issuer/audience and trusted key rotation. Legacy tokens require sign-in again.
- Default to Argon2id, retain legacy PBKDF2 verification, upgrade Admin hashes after successful login, and default explicit session cookies to Secure.
- Surface isolated plugin failures, propagate unexpected auth/permission errors, fix compression ASGI handling and missing imports, and repair the mypy platform setting.

## [0.2.7]

- Project CLI: discover commands once, avoid importing project commands for new/version, flush setup messages, show environment progress and stop after a 120-second timeout with recovery instructions.
- Admin/CMS: distinguish the ORM lifecycle object from legacy SQL adapters so generated ORM applications use their metadata store without page errors.
- Documentation: shared settings/management/ORM workflow and a verified 15-chapter, complete-code project-manager ebook covering Teloce HTML, scoped CSS, signals, SPA routing, staff Admin/CMS and Render.



- Bundle Alpine.js for essential Admin/CMS interactions.
- Add permission-filtered relationship selectors, many-to-many forms, optional
  child inlines, query scoping, field groups and custom widget templates.
- Make ORM imports transactional, show field validation errors, reject stale ORM
  edits, preview dependent deletion and enforce cascade delete permissions.
- Add opt-in ORM Admin/CMS metadata storage with Python migrations and a
  transactional legacy SQLite store copy command.

- Integrate pinned Tortoise ORM through flaxon.db and shared typed settings.
- Add model-driven Python migrations and project management commands; preserve legacy adapters/JSON runners.
- Discover model/Admin metadata from explicitly mounted modules without frontend compilation in management mode.
- Add ORM Admin CRUD, typed fields, bounded relationships, validation and project registry isolation.
- Repair disabled-feature navigation and expired/shared-worker CSRF handling in new starters.
- Enforce model/object permissions in global search, exports and bulk actions; redact credentials in snapshots.
- Require CMS authentication by default and publishing rights across writes/imports/restores; support async authorization.


## [0.2.6]

- Add synchronous and asynchronous module-owned starter commands, exposed through project CLI discovery.
- Refresh the welcome page with an installation-success design, hosted Flaxon logo and website links, and a working Jinax page alongside Teloce. Explain both complete-app options in the generated README and getting-started guide.

- Default `flaxon new` to a modular Teloce full-stack welcome application with TypeScript, scoped styles, a module API, persistent protected admin, and project-local migration/admin commands. Keep `--template basic` available.
- Package the starter assets in Flaxon distributions and correct the generated Flaxon dependency name.
- Add a canonical getting-started guide and a complete documentation directory.

## [0.2.6] — Readable full-stack course

- Shorten the README around Python server and Teloce browser development, keeping the logo.
- Split the full-stack course into ten numbered lesson files with navigation and API coverage maps.
- Add a runnable typed Taskboard using HTML components, TypeScript helpers, validation and reusable components.
- Add compilation/API and browser tests for the Taskboard.


## [0.2.6] — Full-stack page configuration

- Add optional favicon, description, language, theme color, stylesheet and script settings to Teloce page shells.
- Escape head values and validate resource schemes and supported attributes.
- Add a TypeScript/CDN converter example and integration coverage.
- Position Flaxon as a Python full-stack framework; add a full-stack quick start and ten lessons.


All notable changes to Flaxon will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.6]

### Teloce integration

- Generated assets revalidate instead of caching stable router/aliases as immutable.
- Client links respect downloads, targets, same-page fragments and unmatched routes.
- Production router optimization uses MinifyJS, alongside Teloce's native production backend.
- Reload watching includes `.vel` sources and ignores `.flaxon` build output.
- Added integration API documentation and five lessons; shortened the README.

### Changed

- Fixed Jinax `CompositeLoader` so custom Admin and module templates can fall
  back to framework package templates such as `admin/base.html`.
- Admin login now redirects authenticated users back to the dashboard instead
  of rendering a second login form after public-site navigation.
- Expanded the school portal example with a responsive institutional website,
  CMS-backed events, admissions, academics, student-life, contact, calendar,
  and public news pages.
- Updated the root README with the current production boundary, optional
  integrations, Admin/CMS capabilities, modules, and microservice guidance.
- Added a zero-to-hero guide matrix and cross-document navigation to the
  documentation landing page and Quick Start.
- Added documentation for the Admin control plane, service-owned databases,
  remote model adapters, service accounts, events, and Flaxon modules.

## [0.2.5] - 2026-09-24

This release consolidates the Admin/CMS, module, router, OpenAPI, and testing
work completed after 0.2.4. It is the current development baseline for the
framework.

### Added

- Admin control plane routes and pages for service registration, health,
  metrics, logs, traces, queues, events, deployments, API keys, audit, storage,
  backups, and status.
- `ServiceRegistry`, `RemoteServiceClient`, and `RemoteModelAdapter` for
  integrating service-owned APIs without direct cross-service database access.
- `AdminDashboard.mount_module()` for custom Admin pages and extensions built
  with `FlaxonModule` and Jinax.
- CMS workspace APIs for calendar, editorial review, publishing, models,
  media, SEO, comments, menus, transfers, and audit data.
- OpenAPI, Swagger UI, ReDoc, Pydantic, FastMCP, GraphQL, and module examples
  with runnable documentation coverage.

### Changed

- Admin control-plane routes are enabled by default. Pass
  `microservices=False` to `AdminDashboard` when an application does not want
  those routes mounted.
- Documentation now distinguishes development defaults from production
  deployments that require persistent storage, Redis, workers, object storage,
  and external delivery services.

## [0.2.4]

A large amount of work landed between 0.1.0 and this release without
intermediate changelog entries being kept up to date. This entry
consolidates that work rather than reconstructing exact per-commit history.

### Added

- Admin dashboard: user accounts, sessions, role-based access control,
  TOTP-based multi-factor authentication with recovery codes, password
  reset, profile management, and CSRF protection on admin forms
- CMS module (`flaxon.admin.cms`): registrable content types with typed
  fields, full CRUD plus bulk actions, taxonomies (categories/tags),
  comments with a moderation queue, revision history with restore,
  scheduled publishing (safe across multiple worker processes via a
  distributed lock), import/export, an extensibility hook system
  (`add_hook`/`run_hook`), and per-content-type WebSocket live-update
  broadcasting
- `flaxon.modules` -- a Flask-blueprint-style `FlaxonModule` composition
  system: route registration, `requires()` dependency validation against
  the DI container at mount time, prefix decided at mount time (not at
  authoring time), module-scoped `before_request`/`after_request` hooks
  and error handlers, nested modules, module-owned CLI commands, and an
  isolated `ModuleTestClient`
- `flaxon.static` -- real static file serving via `app.mount_static()`,
  path-traversal safe and idempotent across repeated mounts
- Router: specificity-based route matching (a literal path segment now
  always wins over a `<param>` pattern, regardless of registration
  order), `include_router(prefix=...)` re-prefixing support, and
  ambiguous-route collision warnings logged at registration time
- `flaxon migrate` wired to a real `MigrationRunner` engine, supporting
  SQLite/PostgreSQL/MySQL via `--database`, plus `--status`, `--target`,
  `--steps`, and `--dry-run`
- `WebSocketManager` now accepts a pluggable `broadcaster`, enabling
  Redis-backed broadcasting across multiple worker processes
- A real browser-based end-to-end test suite (`tests/browser/`) using
  Playwright
- Allowlist HTML sanitizer (`Sanitizer.allow_html`) wired into CMS
  richtext field validation
- Rate limiting on admin/CMS mutation endpoints

### Fixed

- `flaxon generate schema/service/middleware` produced syntactically
  invalid Python (an unsubstituted template placeholder)
- `flaxon shell` crashed immediately on invocation
- `flaxon schedule`/`flaxon worker` did not actually block or run
  correctly; `schedule --once` was accepted but silently ignored
- `Cache.increment`/`Cache.decrement` were unreachable due to incorrect
  indentation placing them outside the `Cache` class
- `MigrationRunner.status()` could report a negative pending-migration
  count in an edge case
- Path traversal in `FileStorage.save()` for Windows-style backslash
  paths (e.g. `..\outside`), previously only caught on POSIX hosts
- Admin dashboard's own index page returned a 500 (template referenced
  an undefined `url_prefix` variable)
- Admin Add/Edit forms silently discarded all submitted fields (`Request`
  had no `.form()` method to parse form-encoded bodies)
- Static admin assets (CSS/JS) 404'd, since nothing served them
- `flaxon_cli.py`-at-project-root CLI plugin discovery silently found
  nothing when run via the installed `flaxon` console script, because the
  current directory wasn't added to `sys.path`
- `doctor --fix` was a no-op; it now generates a real `SECRET_KEY` into
  `.env` when that check fails

### Removed

- Dead code with no callers anywhere in the codebase: a duplicate ASGI
  protocol implementation (`flaxon/asgi/*`, superseded by the real
  implementation in `Flaxon._handle_http`/`_handle_websocket`), a
  duplicate template engine (`flaxon/jinax/{lexer,parser,compiler,...}.py`,
  superseded by the real Jinja2-backed `Jinax` class), and unused
  alternate route-matching implementations
  (`flaxon/routing/{trie,resolver}.py`)

### Changed

- CMS content update requests are now validated per-field against each
  field's declared type before being persisted

## [0.1.0] - 2026-07-22

### Added
- Initial alpha release
- Core framework prototype
- Example applications: hello_api, jinax_site, react_backend, android_backend
- Comprehensive documentation

### Known Limitations (as of 0.1.0, superseded -- see below)
- WebSocket manager is in-memory only (single-process)
- Rate limiter is in-memory only (single-process)
- No OpenAPI generation yet
- No official plugin system yet
- No authentication/authorization modules yet

---

## Known Limitations (current, as of 0.2.4)

- CMS has no reusable media library -- uploads are per-field and are not
  browsable or reusable across multiple content items
- CMS has no built-in public-facing theme/template rendering system; the
  admin panel and JSON API are provided, but rendering a themed public
  site from content is not built in
- CMS `richtext` fields render as a plain textarea in the admin UI --
  there is no WYSIWYG editor, though the backend sanitizer supports safe
  HTML if you author it by hand
- CMS `relationship` and `repeater` field types require hand-written JSON
  in the admin UI -- there is no dedicated picker or list-editor UI yet
- No global, cross-content-type search (search is scoped to one content
  type at a time)
