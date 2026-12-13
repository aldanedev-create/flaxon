"""
Proxy headers middleware for Flaxon.

This module provides middleware for handling proxy headers like X-Forwarded-*.
"""

from __future__ import annotations

import ipaddress
from typing import Any, cast

from .base import Middleware


class ProxyHeadersMiddleware(Middleware):
    """Proxy headers middleware."""

    def __init__(  # noqa: PLR0917 - additive option on existing positional API
        self,
        app: Any,
        trusted_proxies: list[str] | tuple[str, ...] | None = None,
        forward_for: bool = True,
        forward_proto: bool = True,
        forward_host: bool = True,
        trusted_proxy_count: int | None = None,
    ) -> None:
        super().__init__(app)
        self.trusted_proxies = set(trusted_proxies or [])
        self.forward_for = forward_for
        self.forward_proto = forward_proto
        self.forward_host = forward_host
        # When set, the client is chosen by POSITION from the right of the
        # X-Forwarded-For chain rather than by trusting IP values in the header
        # (which an attacker behind a proxy can inject). This is the hardened
        # mode: configure the known number of proxy hops in front of the app.
        if trusted_proxy_count is not None and trusted_proxy_count < 1:
            raise ValueError("trusted_proxy_count must be >= 1")
        self.trusted_proxy_count = trusted_proxy_count

    def _is_trusted_proxy(self, ip: str) -> bool:
        if not self.trusted_proxies:
            return False

        if "*" in self.trusted_proxies:
            return True

        if ip in self.trusted_proxies:
            return True

        return any(self._ip_in_cidr(ip, cidr) for cidr in self.trusted_proxies)

    def _ip_in_cidr(self, ip: str, cidr: str) -> bool:
        try:
            return ipaddress.ip_address(ip) in ipaddress.ip_network(cidr, strict=False)
        except (ValueError, ImportError):
            return False

    def _get_client_ip(self, scope: dict[str, Any]) -> str | None:
        client = scope.get("client")
        if client:
            return cast("str | None", client[0])
        return None

    def _get_header(self, scope: dict[str, Any], name: str) -> str | None:
        for key, value in scope.get("headers", []):
            if key.lower() == name.lower().encode("latin-1"):
                return cast("str | None", value.decode("latin-1"))
        return None

    def _get_forwarded_for(self, scope: dict[str, Any]) -> list[str]:
        header = self._get_header(scope, "x-forwarded-for")
        if not header:
            return []

        ips = [ip.strip() for ip in header.split(",") if ip.strip()]

        # Hardened mode: trust exactly ``trusted_proxy_count`` hops from the right;
        # the client is the next entry to the left. IP values inside the header are
        # never consulted, so injected "trusted-looking" IPs cannot move the client.
        if self.trusted_proxy_count is not None:
            count = self.trusted_proxy_count
            client_index = len(ips) - 1 - count
            if client_index < 0:
                # Chain shorter than the configured hop count: it cannot be trusted.
                return []
            return [ips[client_index], *ips[:client_index]]

        if not self.trusted_proxies:
            return ips

        result = []
        for ip in reversed(ips):
            if self._is_trusted_proxy(ip):
                continue
            result.append(ip)

        if not result and ips:
            result.append(ips[0])

        return result

    def _get_forwarded_proto(self, scope: dict[str, Any]) -> str | None:
        header = self._get_header(scope, "x-forwarded-proto")
        if header:
            return header.split(",")[0].strip()
        return None

    def _get_forwarded_host(self, scope: dict[str, Any]) -> str | None:
        header = self._get_header(scope, "x-forwarded-host")
        if header:
            return header.split(",")[0].strip()
        return None

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        """Handle the supplied call using this object's configured behavior."""
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        client_ip = self._get_client_ip(scope)
        if not client_ip or not self._is_trusted_proxy(client_ip):
            await self.app(scope, receive, send)
            return

        if self.forward_for:
            forwarded_for = self._get_forwarded_for(scope)
            if forwarded_for:
                scope["client"] = (forwarded_for[0], 0)
                scope["flaxon.forwarded_for"] = forwarded_for

        if self.forward_proto:
            proto = self._get_forwarded_proto(scope)
            if proto in {"http", "https"}:
                scope["scheme"] = proto
                scope["flaxon.forwarded_proto"] = proto

        if self.forward_host:
            self._apply_forwarded_host(scope)

        await self.app(scope, receive, send)

    def _apply_forwarded_host(self, scope: Any) -> None:
        """Apply apply forwarded host."""
        host = self._get_forwarded_host(scope)
        if host:
            headers = list(scope.get("headers", []))
            found = False
            for i, (key, _) in enumerate(headers):
                if key.lower() == b"host":
                    headers[i] = (b"host", host.encode("latin-1"))
                    found = True
                    break
            if not found:
                headers.append((b"host", host.encode("latin-1")))
            scope["headers"] = headers
            scope["flaxon.forwarded_host"] = host
