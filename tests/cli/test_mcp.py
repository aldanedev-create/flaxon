import json

from flaxon.cli.discovery import CommandDiscovery
from flaxon.cli.mcp_server import handle, redact


def call(root, method, **params):
    return handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, root)


def tool(root, name, **arguments):
    return call(root, "tools/call", name=name, arguments=arguments)["result"]


def test_commands_are_registered():
    names = {command.name for command in CommandDiscovery().discover(include_project=False)}
    assert {"mcp", "ai:install"} <= names


def test_lists_read_only_tools(tmp_path):
    names = {item["name"] for item in call(tmp_path, "tools/list")["result"]["tools"]}
    assert names == {"search_api", "search_docs", "list_routes", "describe_models", "check_app"}


def test_routes_come_from_the_project(tmp_path):
    (tmp_path / "app.py").write_text(
        'from flaxon import Flaxon\nprint("noise")\napp = Flaxon("x")\n'
        '@app.get("/hello")\nasync def hello():\n    return {}\n'
    )
    result = tool(tmp_path, "list_routes")
    assert not result["isError"], result
    routes = {row["path"]: row["methods"] for row in json.loads(result["content"][0]["text"])}
    assert "GET" in routes["/hello"]


def test_secrets_are_hidden(tmp_path):
    (tmp_path / ".env").write_text('FLAXON_SECRET_KEY="super-secret-value"\n')
    assert redact("key is super-secret-value", tmp_path) == "key is [hidden]"
    (tmp_path / "app.py").write_text('raise RuntimeError("super-secret-value")\n')
    result = tool(tmp_path, "list_routes")
    assert result["isError"] and "super-secret-value" not in result["content"][0]["text"]


def test_search_api_finds_installed_names(tmp_path):
    assert "flaxon.Flaxon" in tool(tmp_path, "search_api", query="Flaxon application")["content"][0]["text"]


def test_search_docs_reports_matches_and_outages(tmp_path, monkeypatch):
    from flaxon.cli import mcp_server
    from flaxon.version import __version__

    monkeypatch.setattr(
        mcp_server, "fetch_docs", lambda: f"# Flaxon {__version__}\n\n## Routing\nUse app.get.\n"
    )
    assert "Use app.get." in tool(tmp_path, "search_docs", query="routing")["content"][0]["text"]

    def offline():
        raise OSError("no network")

    monkeypatch.setattr(mcp_server, "fetch_docs", offline)
    assert "could not be reached" in tool(tmp_path, "search_docs", query="x")["content"][0]["text"]
