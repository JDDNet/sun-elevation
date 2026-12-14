"""ha_client: fake the Supervisor with aioresponses, or a real local server
where aioresponses cannot reach (Unix socket, WebSocket)."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from aiohttp import WSMsgType, web
from aioresponses import aioresponses
from yarl import URL

from sun_elevation.ha_client import HaApiError, HaClient

BASE = "http://supervisor"
TOKEN = "test-token"


@pytest.fixture
async def client() -> AsyncIterator[HaClient]:
    async with HaClient(base_url=BASE, token=TOKEN, supervisor_socket="") as c:
        yield c


def sent_headers(mock: aioresponses, method: str, url: str) -> dict[str, str]:
    return mock.requests[(method, URL(url))][0].kwargs["headers"]


async def test_supervisor_over_tcp_sends_the_token(mock: aioresponses, client: HaClient) -> None:
    url = f"{BASE}/addons/self/info"
    mock.get(url, payload={"result": "ok", "data": {"version": "0.1.0"}})

    assert await client.supervisor("GET", "/addons/self/info") == {"version": "0.1.0"}
    assert sent_headers(mock, "GET", url) == {"Authorization": f"Bearer {TOKEN}"}


async def test_supervisor_error_envelope_raises(mock: aioresponses, client: HaClient) -> None:
    mock.get(f"{BASE}/info", status=403, payload={"result": "error", "message": "Forbidden"})

    with pytest.raises(HaApiError, match=r"failed \(403\): Forbidden") as err:
        await client.supervisor("GET", "/info")
    assert err.value.status == 403


async def test_missing_token_raises() -> None:
    async with HaClient(base_url=BASE, token="", supervisor_socket="") as client:
        with pytest.raises(HaApiError, match="SUPERVISOR_TOKEN is not set"):
            await client.supervisor("GET", "/info")


async def test_core_rest_goes_through_the_proxy(mock: aioresponses, client: HaClient) -> None:
    url = f"{BASE}/core/api/states"
    mock.get(url, payload=[{"entity_id": "sun.sun"}])

    assert await client.core("GET", "/states") == [{"entity_id": "sun.sun"}]
    assert sent_headers(mock, "GET", url) == {"Authorization": f"Bearer {TOKEN}"}


async def test_core_error_raises(mock: aioresponses, client: HaClient) -> None:
    mock.post(f"{BASE}/core/api/services/light/turn_on", status=401, body="401: Unauthorized")

    with pytest.raises(HaApiError, match=r"failed \(401\)") as err:
        await client.core("POST", "/services/light/turn_on", json={})
    assert err.value.status == 401


@pytest.fixture
def socket_path() -> Iterator[Path]:
    # Unix socket paths are capped near 104 bytes, so stay out of pytest's tmp_path.
    folder = Path(tempfile.mkdtemp(prefix="ha", dir="/tmp"))
    yield folder / "supervisor.sock"
    shutil.rmtree(folder)


async def test_supervisor_prefers_the_socket(socket_path: Path) -> None:
    seen: dict[str, str | None] = {}

    async def info(request: web.Request) -> web.Response:
        seen["authorization"] = request.headers.get("Authorization")
        return web.json_response({"result": "ok", "data": {"slug": "sun-elevation"}})

    server = web.Application()
    server.router.add_get("/addons/self/info", info)
    runner = web.AppRunner(server)
    await runner.setup()
    await web.UnixSite(runner, str(socket_path)).start()
    try:
        async with HaClient(token=None, supervisor_socket=str(socket_path)) as client:
            assert client.uses_supervisor_socket
            assert await client.supervisor("GET", "/addons/self/info") == {"slug": "sun-elevation"}
    finally:
        await runner.cleanup()
    assert seen == {"authorization": None}


async def test_absent_socket_file_falls_back_to_tcp(mock: aioresponses, socket_path: Path) -> None:
    mock.get(f"{BASE}/info", payload={"result": "ok", "data": {}})
    async with HaClient(base_url=BASE, token=TOKEN, supervisor_socket=str(socket_path)) as client:
        assert not client.uses_supervisor_socket
        assert await client.supervisor("GET", "/info") == {}


@pytest.fixture
async def core_ws() -> AsyncIterator[str]:
    """A fake Core WebSocket that accepts TOKEN; yields its base URL."""

    async def handler(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"type": "auth_required"})
        auth = await ws.receive_json()
        ok = auth == {"type": "auth", "access_token": TOKEN}
        await ws.send_json(
            {"type": "auth_ok"} if ok else {"type": "auth_invalid", "message": "bad"}
        )
        await ws.close()
        return ws

    server = web.Application()
    server.router.add_get("/core/websocket", handler)
    runner = web.AppRunner(server)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
    yield f"http://127.0.0.1:{port}"
    await runner.cleanup()


async def test_core_websocket_authenticates(core_ws: str) -> None:
    async with HaClient(base_url=core_ws, token=TOKEN, supervisor_socket="") as client:
        ws = await client.core_websocket()
        assert (await ws.receive()).type in (WSMsgType.CLOSE, WSMsgType.CLOSED)
        await ws.close()


async def test_core_websocket_rejected_token_raises(core_ws: str) -> None:
    async with HaClient(base_url=core_ws, token="wrong", supervisor_socket="") as client:
        with pytest.raises(HaApiError, match="auth failed: bad"):
            await client.core_websocket()
