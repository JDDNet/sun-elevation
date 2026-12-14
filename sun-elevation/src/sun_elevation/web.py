"""The ingress web UI: aiohttp.web on port 8099, reachable only by the Supervisor.

Home Assistant shows this UI under a path that differs per installation
(`/api/hassio_ingress/<token>/`). Link with relative URLs (`status`, not
`/status`); `base_path()` gives the prefix where an absolute URL is unavoidable.
"""

from __future__ import annotations

import asyncio
import html
import logging
from collections.abc import Mapping
from typing import Any

from aiohttp import web
from aiohttp.typedefs import Handler

_LOGGER = logging.getLogger(__name__)

INGRESS_PORT = 8099  # the Supervisor's default, so config.yaml leaves ingress_port out
SUPERVISOR_IP = "172.30.32.2"  # every ingress request arrives from this address
ALLOWED_PEERS = web.AppKey("allowed_peers", frozenset[str])
# The latest reading, e.g. {"elevation": 12.3}; empty before the first one.
LATEST = web.AppKey("latest", Mapping[str, Any])


@web.middleware
async def only_supervisor(request: web.Request, handler: Handler) -> web.StreamResponse:
    """Refuse every client except the Supervisor's ingress proxy."""
    if request.remote not in request.app[ALLOWED_PEERS]:
        _LOGGER.warning("Refused %s %s from %s", request.method, request.path, request.remote)
        raise web.HTTPForbidden()
    return await handler(request)


def base_path(request: web.Request) -> str:
    """The path Home Assistant serves this UI under, without a trailing slash.

    X-Forwarded-Prefix comes from Home Assistant 2026.12 on; X-Ingress-Path is
    the deprecated copy of the same value. Use one, never both.
    """
    prefix = request.headers.get("X-Forwarded-Prefix") or request.headers.get("X-Ingress-Path", "")
    return prefix.rstrip("/")


def user_name(request: web.Request) -> str | None:
    """The logged-in Home Assistant user, when the Supervisor knows one."""
    return request.headers.get("X-Remote-User-Display-Name") or request.headers.get(
        "X-Remote-User-Name"
    )


async def index(request: web.Request) -> web.Response:
    # <base> makes the relative links resolve under the ingress path even
    # when the browser's URL lacks its trailing slash.
    base = html.escape(base_path(request) + "/", quote=True)
    who = html.escape(user_name(request) or "there")
    elevation = request.app[LATEST].get("elevation")
    reading = (
        "No reading yet."
        if elevation is None
        else f"The sun is at {html.escape(f'{elevation:.1f}')}° elevation."
    )
    page = f"""<!doctype html>
<html><head><meta charset="utf-8"><base href="{base}"><title>Sun elevation</title></head>
<body><h1>Hello, {who}</h1><p>{reading}</p><p><a href="status">Status as JSON</a></p></body></html>
"""
    return web.Response(text=page, content_type="text/html")


async def status(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "elevation": request.app[LATEST].get("elevation")})


def create_app(
    *,
    allowed_peers: frozenset[str] = frozenset({SUPERVISOR_IP}),
    latest: Mapping[str, Any] | None = None,
) -> web.Application:
    """Build the UI over `latest`, which the app keeps updating.

    Tests pass `allowed_peers={"127.0.0.1"}`.
    """
    app = web.Application(middlewares=[only_supervisor])
    app[ALLOWED_PEERS] = allowed_peers
    app[LATEST] = latest if latest is not None else {}
    app.router.add_get("/", index)
    app.router.add_get("/status", status)
    return app


async def serve(app: web.Application, *, host: str = "0.0.0.0", port: int = INGRESS_PORT) -> None:
    """Serve `app` until cancelled."""
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, host, port).start()
        _LOGGER.info("Web UI listening on port %d", port)
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
