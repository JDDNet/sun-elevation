"""The single place that knows how to reach Core and the Supervisor.

Core: through the Supervisor's proxy over TCP (`/core/api`, `/core/websocket`),
which needs `homeassistant_api: true` in config.yaml.
Supervisor: over the Unix socket in SUPERVISOR_SOCKET when it exists, otherwise
over TCP with SUPERVISOR_TOKEN (deprecated by the Supervisor, still working).
When Core gets its own socket, only this module changes.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import TracebackType
from typing import Any

import aiohttp

DEFAULT_BASE_URL = "http://supervisor"
# Over a Unix socket the host name is ignored; Bashio uses localhost too.
SOCKET_BASE_URL = "http://localhost"


class HaApiError(Exception):
    """A call to Core or the Supervisor failed.

    `status` is the HTTP status of the failed response, or None when there was
    none (no token, a WebSocket handshake), so callers can tell a fatal refusal
    (401, 403) from a passing failure (502 while Core restarts).
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class HaClient:
    """Calls Core and the Supervisor. Use as `async with HaClient() as client:`.

    Every argument defaults to what the Supervisor provides; tests pass fakes.
    """

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        token: str | None = None,
        supervisor_socket: str | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token if token is not None else os.environ.get("SUPERVISOR_TOKEN")
        if supervisor_socket is None:
            supervisor_socket = os.environ.get("SUPERVISOR_SOCKET")
        self._socket_path = supervisor_socket or None
        self._tcp_session: aiohttp.ClientSession | None = None
        self._socket_session: aiohttp.ClientSession | None = None

    async def __aenter__(self) -> HaClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()

    async def close(self) -> None:
        for session in (self._tcp_session, self._socket_session):
            if session is not None:
                await session.close()
        self._tcp_session = self._socket_session = None

    @property
    def uses_supervisor_socket(self) -> bool:
        """True when Supervisor calls go over the Unix socket."""
        return self._socket_path is not None and Path(self._socket_path).is_socket()

    async def supervisor(self, method: str, path: str, *, json: Any = None) -> Any:
        """Call the Supervisor API, e.g. ("GET", "/addons/self/info").

        Returns the `data` part of the Supervisor's `{"result": "ok"}` envelope.
        """
        if self.uses_supervisor_socket:
            session = self._socket()
            url = SOCKET_BASE_URL + path
            headers: dict[str, str] = {}  # the socket identifies the caller
        else:
            session = self._tcp()
            url = self._base_url + path
            headers = self._auth_headers()
        async with session.request(method, url, json=json, headers=headers) as resp:
            body = await _read_json(resp, f"Supervisor {method} {path}")
            if resp.status >= 400 or not isinstance(body, dict) or body.get("result") != "ok":
                message = body.get("message") if isinstance(body, dict) else body
                raise HaApiError(
                    f"Supervisor {method} {path} failed ({resp.status}): {message}", resp.status
                )
        return body.get("data")

    async def core(self, method: str, path: str, *, json: Any = None) -> Any:
        """Call Core's REST API, e.g. ("GET", "/states"); returns Core's JSON as is."""
        url = f"{self._base_url}/core/api{path}"
        async with self._tcp().request(
            method, url, json=json, headers=self._auth_headers()
        ) as resp:
            if resp.status >= 400:
                raise HaApiError(
                    f"Core {method} {path} failed ({resp.status}): {await resp.text()}", resp.status
                )
            return await _read_json(resp, f"Core {method} {path}")

    async def core_websocket(self) -> aiohttp.ClientWebSocketResponse:
        """Open Core's WebSocket API and authenticate. The caller closes it."""
        scheme, rest = self._base_url.split("://", 1)
        url = f"{'wss' if scheme == 'https' else 'ws'}://{rest}/core/websocket"
        ws = await self._tcp().ws_connect(url)
        try:
            hello = await ws.receive_json()
            if hello.get("type") != "auth_required":
                raise HaApiError(f"Core WebSocket sent {hello!r} instead of auth_required")
            await ws.send_json({"type": "auth", "access_token": self._require_token()})
            reply = await ws.receive_json()
            if reply.get("type") != "auth_ok":
                raise HaApiError(f"Core WebSocket auth failed: {reply.get('message', reply)}")
        except BaseException:
            await ws.close()
            raise
        return ws

    def _tcp(self) -> aiohttp.ClientSession:
        if self._tcp_session is None:
            self._tcp_session = aiohttp.ClientSession()
        return self._tcp_session

    def _socket(self) -> aiohttp.ClientSession:
        if self._socket_session is None:
            assert self._socket_path is not None
            connector = aiohttp.UnixConnector(path=self._socket_path)
            self._socket_session = aiohttp.ClientSession(connector=connector)
        return self._socket_session

    def _require_token(self) -> str:
        if not self._token:
            raise HaApiError("SUPERVISOR_TOKEN is not set; is this running under the Supervisor?")
        return self._token

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._require_token()}"}


async def _read_json(resp: aiohttp.ClientResponse, call: str) -> Any:
    try:
        return await resp.json(content_type=None)
    except ValueError as err:
        raise HaApiError(
            f"{call} returned {resp.status} with a body that is not JSON", resp.status
        ) from err
