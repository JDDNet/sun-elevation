"""web: the ingress UI, served by aiohttp's test server on 127.0.0.1."""

from __future__ import annotations

import asyncio
import socket
from collections.abc import AsyncIterator

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from sun_elevation.web import create_app, serve

LOCAL = frozenset({"127.0.0.1"})


@pytest.fixture
async def ui() -> AsyncIterator[TestClient]:
    async with TestClient(TestServer(create_app(allowed_peers=LOCAL))) as client:
        yield client


async def test_index_uses_relative_links(ui: TestClient) -> None:
    resp = await ui.get("/")
    assert resp.status == 200
    page = await resp.text()
    assert '<base href="/">' in page
    assert 'href="status"' in page


async def test_refuses_everyone_but_the_supervisor() -> None:
    async with TestClient(TestServer(create_app())) as client:
        assert (await client.get("/")).status == 403


async def test_base_path_prefers_x_forwarded_prefix(ui: TestClient) -> None:
    headers = {
        "X-Forwarded-Prefix": "/api/hassio_ingress/new/",
        "X-Ingress-Path": "/api/hassio_ingress/old",
    }
    page = await (await ui.get("/", headers=headers)).text()
    assert '<base href="/api/hassio_ingress/new/">' in page


async def test_base_path_falls_back_to_x_ingress_path(ui: TestClient) -> None:
    page = await (await ui.get("/", headers={"X-Ingress-Path": "/api/hassio_ingress/old"})).text()
    assert '<base href="/api/hassio_ingress/old/">' in page


async def test_greets_the_ingress_user_escaped(ui: TestClient) -> None:
    page = await (await ui.get("/", headers={"X-Remote-User-Display-Name": "<Ann>"})).text()
    assert "Hello, &lt;Ann&gt;" in page


async def test_status_is_json(ui: TestClient) -> None:
    assert await (await ui.get("status")).json() == {"ok": True, "elevation": None}


async def test_pages_show_the_latest_elevation() -> None:
    latest: dict[str, float] = {}
    app = create_app(allowed_peers=LOCAL, latest=latest)
    async with TestClient(TestServer(app)) as client:
        assert "No reading yet." in await (await client.get("/")).text()
        latest["elevation"] = 12.345
        assert "The sun is at 12.3° elevation." in await (await client.get("/")).text()
        assert await (await client.get("status")).json() == {"ok": True, "elevation": 12.345}


async def test_serve_listens_until_cancelled() -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    task = asyncio.create_task(serve(create_app(allowed_peers=LOCAL), host="127.0.0.1", port=port))
    try:
        async with aiohttp.ClientSession() as session:
            for _ in range(50):
                try:
                    async with session.get(f"http://127.0.0.1:{port}/status") as resp:
                        assert resp.status == 200
                        break
                except aiohttp.ClientConnectorError:
                    await asyncio.sleep(0.02)
            else:
                pytest.fail("server never started")
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
