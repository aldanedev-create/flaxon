"""Regression tests for defects the strict type check surfaced."""

from __future__ import annotations

import ast
import asyncio
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from flaxon.config import Settings
from flaxon.database.health import DatabaseHealthCheck
from flaxon.jinax.sandbox import Sandbox
from flaxon.utils.dates import format_timestamp, parse_date


def test_parse_date_converts_datetime_to_a_plain_date():
    # datetime is a subclass of date, so it used to be returned unchanged
    result = parse_date(datetime(2024, 5, 17, 13, 45))
    assert result == date(2024, 5, 17)
    assert type(result) is date


def test_parse_date_still_passes_dates_and_strings_through():
    assert parse_date(date(2024, 1, 2)) == date(2024, 1, 2)
    assert parse_date("2024-01-02") == date(2024, 1, 2)
    assert parse_date(None) is None


def test_format_timestamp_handles_numbers_datetimes_and_garbage():
    assert format_timestamp(5) == 5.0
    assert format_timestamp(datetime(1970, 1, 2)) is not None
    assert format_timestamp("nope") is None  # type: ignore[arg-type]


def test_settings_accepts_an_object_without_a_file_attribute(tmp_path):
    # module.__file__ was evaluated eagerly even though BASE_DIR was set
    settings = Settings(SimpleNamespace(BASE_DIR=tmp_path, DEBUG=True))
    assert settings.root == tmp_path.resolve()


def test_database_health_reports_healthy_without_pool_statistics():
    class Db:
        async def fetch_val(self, query):
            return 1

    result = asyncio.run(DatabaseHealthCheck(Db()).check())
    assert result["status"] == "healthy"
    assert result["pool_size"] is None


def test_sandbox_rejects_dict_unpacking_explicitly():
    sandbox = Sandbox()
    tree = ast.parse("{**other}", mode="eval")
    with pytest.raises(ValueError, match="dict unpacking"):
        sandbox._evaluate_node(tree.body, {"other": {}})
    assert sandbox.evaluate("{**other}", {"other": {}}) is None  # evaluate() maps errors to None
    assert sandbox.evaluate("{'a': 1}", {}) == {"a": 1}
