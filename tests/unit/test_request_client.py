"""Request.client exposes the ASGI peer address; the access/audit loggers depend on it."""

from __future__ import annotations

import pytest

from flaxon.http.request import Request
from flaxon.logging.access import AccessLogger
from flaxon.logging.audit import AuditMiddleware


def _request(**scope: object) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "headers": [], **scope}, None)


def test_client_returns_host_and_port():
    assert _request(client=("203.0.113.9", 4433)).client == ("203.0.113.9", 4433)


def test_client_accepts_the_list_form_some_servers_send():
    assert _request(client=["203.0.113.9", 4433]).client == ("203.0.113.9", 4433)


def test_client_is_none_when_the_server_gave_no_peer():
    assert _request().client is None


@pytest.mark.parametrize("middleware", [AccessLogger, AuditMiddleware])
def test_loggers_resolve_the_peer_ip_without_a_forwarded_header(middleware):
    instance = middleware.__new__(middleware)
    assert instance._get_client_ip(_request(client=("198.51.100.7", 1))) == "198.51.100.7"
    assert instance._get_client_ip(_request()) == "-"
