"""Shared defaults for outbound httpx.AsyncClient instances.

Centralizes the timeout and connection-pool bounds used by literature
provider clients (1.4) and the PubTator client streaming guard (1.6).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import httpx

DEFAULT_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
DEFAULT_LIMITS = httpx.Limits(max_connections=20, max_keepalive_connections=10)


def default_async_client(
    *,
    headers: dict[str, str] | None = None,
    timeout: httpx.Timeout | None = None,
    limits: httpx.Limits | None = None,
) -> httpx.AsyncClient:
    """Return an httpx.AsyncClient with bounded timeout + connection pool."""
    return httpx.AsyncClient(
        timeout=timeout or DEFAULT_TIMEOUT,
        limits=limits or DEFAULT_LIMITS,
        headers=headers,
    )


def allowed_https_origins(base_url: str) -> frozenset[tuple[str, str, int | None]]:
    """Return allowed HTTPS (scheme, host, port) origins derived from a base URL."""
    parsed = httpx.URL(base_url)
    host = (parsed.host or "").lower()
    if not host:
        return frozenset()
    origins = {("https", host, parsed.port)}
    if host == "www.ncbi.nlm.nih.gov":
        origins.add(("https", "ncbi.nlm.nih.gov", parsed.port))
    return frozenset(origins)


def make_origin_guard_hook(
    base_url: str,
    on_disallowed: Callable[[httpx.Request], Exception],
) -> Callable[[httpx.Request], Awaitable[None]]:
    """Return an async httpx request hook rejecting non-HTTPS or off-origin URLs."""
    origins = allowed_https_origins(base_url)

    async def _guard(request: httpx.Request) -> None:
        origin = (request.url.scheme.lower(), (request.url.host or "").lower(), request.url.port)
        if origin not in origins:
            raise on_disallowed(request)

    return _guard
