"""A small, read-only Model Context Protocol server for Flaxon development.

It speaks JSON-RPC over standard input and output. It edits nothing and offers no
shell. Listing routes or models imports your project, which runs its import-time code.
"""

from __future__ import annotations

import inspect
import json
import os
import re
import subprocess
import sys
import urllib.request
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Any

from flaxon.version import __version__

DOCS_URL = "https://flaxon-website.vercel.app/llms-full.txt"
_SUBMODULES = "routing http validation websocket tasks testing db admin security mail files modules"
API_MODULES = ["flaxon", *(f"flaxon.{name}" for name in _SUBMODULES.split())]
SECRET_NAME = re.compile(r"SECRET|KEY|PASSWORD|TOKEN|DATABASE_URL|DSN", re.I)
MARKER = "@@flaxon-mcp@@"

ROUTES_SCRIPT = """
import json, sys
from flaxon.utils.import_string import import_string
app = import_string(sys.argv[1])
rows = [{"path": r.path, "methods": sorted(r.methods)} for r in app.router.routes]
rows += [{"path": r.path, "methods": ["WEBSOCKET"]} for r in app.router.websocket_routes]
print("@@flaxon-mcp@@" + json.dumps(rows))
"""

MODELS_SCRIPT = """
import json
import models
from tortoise.models import Model
rows = []
for name, value in vars(models).items():
    if isinstance(value, type) and issubclass(value, Model) and value is not Model:
        fields = {key: type(field).__name__ for key, field in value._meta.fields_map.items()}
        rows.append({"model": name, "fields": fields})
print("@@flaxon-mcp@@" + json.dumps(rows))
"""


def redact(text: str, root: Path) -> str:
    """Remove secret values from text before it leaves this machine's project."""
    values = [value for name, value in os.environ.items() if SECRET_NAME.search(name)]
    env_file = root / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            name, separator, value = line.partition("=")
            if separator and SECRET_NAME.search(name):
                values.append(value.strip().strip("\"'"))
    for value in sorted(values, key=len, reverse=True):
        if len(value) >= 6:
            text = text.replace(value, "[hidden]")
    return text


def run_python(root: Path, arguments: list[str]) -> subprocess.CompletedProcess[str]:
    """Run python."""
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(filter(None, [str(root), os.environ.get("PYTHONPATH")])),
    }
    return subprocess.run(  # noqa: S603 - this Python, fixed arguments, no shell
        [sys.executable, *arguments],
        cwd=root,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )


def run_script(root: Path, script: str, *arguments: str) -> str:
    """Run script."""
    result = run_python(root, ["-c", script, *arguments])
    for line in result.stdout.splitlines():
        if line.startswith(MARKER):
            return line[len(MARKER) :]
    raise RuntimeError("Could not load the project:\n" + result.stderr[-2000:])


def rank(query: str, items: list[tuple[str, str]], limit: int = 5) -> list[str]:
    """Rank."""
    terms = set(re.findall(r"[a-z0-9_]{3,}", query.lower()))
    scored = []
    for title, body in items:
        score = sum(3 * (term in title.lower()) + (term in body.lower()) for term in terms)
        if score:
            scored.append((score, -len(body), body))
    return [body for _, _, body in sorted(scored, reverse=True)[:limit]]


def search_api(query: str) -> str:
    """Search the installed package, so the answer always matches the installed version."""
    items = []
    for module_name in API_MODULES:
        try:
            module = import_module(module_name)
        except ImportError:
            continue
        for name in getattr(module, "__all__", []):
            value = getattr(module, name, None)
            if not callable(value):
                continue
            try:
                signature = str(inspect.signature(value))
            except (TypeError, ValueError):
                signature = ""
            summary = (inspect.getdoc(value) or "").split("\n")[0]
            items.append((name, f"{module_name}.{name}{signature}\n  {summary}"))
    return "\n".join(rank(query, items, 8)) or "Nothing in the public API matches."


def fetch_docs() -> str:
    """Fetch docs."""
    with urllib.request.urlopen(DOCS_URL, timeout=20) as response:
        return str(response.read(3_000_000).decode("utf-8", errors="replace"))


def search_docs(query: str) -> str:
    """Search docs."""
    try:
        text = fetch_docs()
    except OSError as exc:
        return f"The online documentation could not be reached ({exc}). Use search_api, which works offline."
    parts = [part for part in re.split(r"(?m)^(?=#{1,3} )", text) if part.strip()]
    found = rank(query, [(part.split("\n")[0], part[:3000]) for part in parts], 3)
    note = (
        ""
        if __version__ in text[:2000]
        else f"Warning: these docs may not match installed Flaxon {__version__}.\n\n"
    )
    return note + ("\n\n".join(found) or "No documentation section matches.")


def check_app(root: Path) -> str:
    """Check app."""
    if not (root / "management.py").is_file():
        return "There is no management.py here. Use list_routes to check that the app imports."
    result = run_python(root, ["management.py", "check"])
    status = "passed" if result.returncode == 0 else "failed"
    return f"check {status}\n{result.stdout[-3000:]}{result.stderr[-3000:]}"


def text_argument(name: str) -> dict[str, Any]:
    """Text argument."""
    return {"type": "object", "properties": {name: {"type": "string"}}, "required": [name]}


NO_ARGUMENTS: dict[str, Any] = {"type": "object", "properties": {}}
TOOLS: dict[str, tuple[str, dict[str, Any], Callable[[Path, dict[str, Any]], str]]] = {
    "search_api": (
        f"Search the public API of the installed Flaxon {__version__}.",
        text_argument("query"),
        lambda root, args: search_api(str(args.get("query", ""))),
    ),
    "search_docs": (
        "Search the online Flaxon documentation.",
        text_argument("query"),
        lambda root, args: search_docs(str(args.get("query", ""))),
    ),
    "list_routes": (
        "List the routes of this project's app (default app:app).",
        {"type": "object", "properties": {"app": {"type": "string"}}},
        lambda root, args: run_script(root, ROUTES_SCRIPT, str(args.get("app") or "app:app")),
    ),
    "describe_models": (
        "List the database models in models.py with their field types. No data is read.",
        NO_ARGUMENTS,
        lambda root, args: run_script(root, MODELS_SCRIPT),
    ),
    "check_app": (
        "Run 'python management.py check' for this project.",
        NO_ARGUMENTS,
        lambda root, args: check_app(root),
    ),
}


def handle(message: dict[str, Any], root: Path) -> dict[str, Any] | None:
    """Answer one JSON-RPC message. Notifications get no reply."""
    if "id" not in message:
        return None
    method = message.get("method")
    params = message.get("params") or {}
    reply: dict[str, Any] = {"jsonrpc": "2.0", "id": message["id"]}
    if method == "initialize":
        reply["result"] = {
            "protocolVersion": params.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "flaxon", "version": __version__},
        }
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {
            "tools": [{"name": n, "description": d, "inputSchema": s} for n, (d, s, _) in TOOLS.items()]
        }
    elif method == "tools/call" and params.get("name") in TOOLS:
        try:
            text, failed = TOOLS[params["name"]][2](root, params.get("arguments") or {}), False
        except Exception as exc:  # report the problem to the assistant instead of exiting
            text, failed = str(exc), True
        reply["result"] = {"content": [{"type": "text", "text": redact(text, root)}], "isError": failed}
    else:
        reply["error"] = {"code": -32601, "message": "Unknown method or tool"}
    return reply


def serve(root: Path) -> None:
    """Serve."""
    output = sys.stdout
    sys.stdout = sys.stderr  # stray prints must not corrupt the protocol
    try:
        for line in sys.stdin:
            try:
                message = json.loads(line)
                reply = handle(message, root)
            except (ValueError, AttributeError, TypeError):
                reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Bad message"}}
            if reply is not None:
                print(json.dumps(reply), file=output, flush=True)
    finally:
        sys.stdout = output
