"""Commands that connect AI coding tools to a Flaxon project."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from flaxon.cli.base import Command
from flaxon.cli.mcp_server import serve
from flaxon.version import __version__

RULES = """# Flaxon project rules

This project uses Flaxon (Python), installed version {version}.

- Do not guess API names. Use the `flaxon` MCP tools `search_api` and `search_docs`.
- Documentation: https://flaxon-website.vercel.app/llms-full.txt
- After a change, run `python management.py check` and the tests.
- Filter private data by the signed-in user. Never print or commit `.env` values.
"""


class MCPCommand(Command):
    """The MCPCommand command."""

    def __init__(self) -> None:
        """Register the command name and help."""
        super().__init__(
            name="mcp",
            handler=self._run,
            help_text="Start the read-only MCP server for AI tools",
            description="Serve Flaxon development tools over standard input and output",
        )

    def _run(self, args: argparse.Namespace, console: Any) -> int:
        """Run."""
        serve(Path.cwd())
        return 0


class AIInstallCommand(Command):
    """The AIInstallCommand command."""

    def __init__(self) -> None:
        """Register the command name and help."""
        super().__init__(
            name="ai:install",
            handler=self._run,
            help_text="Add AI rules and MCP settings to this project",
            description="Write AGENTS.md and .mcp.json without overwriting your files",
        )

    def _run(self, args: argparse.Namespace, console: Any) -> int:
        """Run."""
        rules = Path("AGENTS.md")
        if rules.exists():
            console.info("AGENTS.md exists; left unchanged.")
        else:
            rules.write_text(RULES.format(version=__version__), encoding="utf-8")
            console.success("Wrote AGENTS.md")
        config = Path(".mcp.json")
        data = json.loads(config.read_text(encoding="utf-8")) if config.exists() else {}
        servers = data.setdefault("mcpServers", {})
        if "flaxon" in servers:
            console.info(".mcp.json already has a flaxon server; left unchanged.")
        else:
            servers["flaxon"] = {"command": sys.executable, "args": ["-m", "flaxon", "mcp"]}
            config.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            console.success("Added the flaxon server to .mcp.json (it holds this computer's Python path)")
        return 0
