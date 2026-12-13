"""HTTP exceptions carry response headers, and routers expose HEAD/OPTIONS decorators."""

from __future__ import annotations

import pytest

from flaxon import Flaxon
from flaxon.http.exceptions import ServiceUnavailable, TooManyRequests, Unauthorized
from flaxon.routing.group import RouteGroup
from flaxon.routing.router import Router
from flaxon.testing import TestClient


@pytest.mark.parametrize("exception", [Unauthorized, TooManyRequests, ServiceUnavailable])
def test_header_carrying_exceptions_can_be_constructed(exception):
    exception()  # previously raised TypeError: unexpected keyword argument 'headers'


def test_service_unavailable_sets_retry_after_only_when_given():
    assert ServiceUnavailable().headers == {}
    assert ServiceUnavailable(retry_after=5).headers == {"Retry-After": "5"}


def test_unauthorized_response_includes_www_authenticate():
    app = Flaxon("headers")

    @app.get("/secret")
    async def secret():
        raise Unauthorized(scheme="Bearer")

    response = TestClient(app).get("/secret")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_too_many_requests_response_includes_retry_after():
    app = Flaxon("headers")

    @app.get("/slow")
    async def slow():
        raise TooManyRequests(retry_after=30)

    response = TestClient(app).get("/slow")
    assert response.status_code == 429
    assert response.headers["retry-after"] == "30"


def test_router_registers_head_and_options_routes():
    router = Router()

    @router.head("/probe")
    async def probe_head():
        return ""

    @router.options("/probe")
    async def probe_options():
        return ""

    assert {m for route in router.routes for m in route.methods} >= {"HEAD", "OPTIONS"}


def test_route_group_head_and_options_delegate_to_the_router():
    group = RouteGroup(prefix="/v1")

    @group.head("/ping")
    async def ping_head():
        return ""

    @group.options("/ping")
    async def ping_options():
        return ""

    assert {m for route in group.router.routes for m in route.methods} >= {"HEAD", "OPTIONS"}
