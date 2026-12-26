"""The GraphQL playground pages must ship in the installed package."""

import tomllib
from pathlib import Path

from flaxon import Flaxon
from flaxon.testing import TestClient

ROOT = Path(__file__).resolve().parents[2]


def test_playground_html_is_package_data():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "graphql/playground/*.html" in config["tool"]["setuptools"]["package-data"]["flaxon"]


def test_playground_page_loads():
    app = Flaxon("graphql")
    app.enable_graphql()
    assert TestClient(app).get("/graphql").status_code == 200
