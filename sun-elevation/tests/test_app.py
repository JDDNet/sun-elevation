"""app: the elevation job reads sun.sun through the Core proxy every interval."""

from __future__ import annotations

import asyncio
import functools
import json
import logging
from collections.abc import AsyncIterator, Mapping
from typing import Any

import aiohttp
import pytest
from aioresponses import aioresponses
from fake_mqtt import FakeMqtt

from sun_elevation import app, mqtt
from sun_elevation.app import track_elevation
from sun_elevation.ha_client import HaApiError, HaClient
from sun_elevation.settings import Settings
from sun_elevation.web import LATEST

BASE = "http://supervisor"
SUN_URL = f"{BASE}/core/api/states/sun.sun"
SETTINGS = Settings(log_level=logging.INFO, interval=0)


def sun(elevation: object) -> dict[str, Any]:
    return {
        "entity_id": "sun.sun",
        "state": "above_horizon",
        "attributes": {"elevation": elevation},
    }


@pytest.fixture
async def client() -> AsyncIterator[HaClient]:
    async with HaClient(base_url=BASE, token="t", supervisor_socket="") as c:
        yield c


def stop_after(stop: asyncio.Event, calls: int) -> Any:
    """An aioresponses callback that sets `stop` on the `calls`-th request."""
    count = 0

    def callback(url: Any, **_: Any) -> None:
        nonlocal count
        count += 1
        if count >= calls:
            stop.set()

    return callback


async def run_job(client: HaClient, stop: asyncio.Event) -> list[Mapping[str, Any]]:
    values: list[Mapping[str, Any]] = []
    await asyncio.wait_for(track_elevation(SETTINGS, client, stop, values.append), timeout=2)
    return values


async def test_hands_on_each_elevation(mock: aioresponses, client: HaClient) -> None:
    stop = asyncio.Event()
    mock.get(SUN_URL, payload=sun(12.3))
    mock.get(SUN_URL, payload=sun(14.0), callback=stop_after(stop, 1))
    assert await run_job(client, stop) == [{"elevation": 12.3}, {"elevation": 14.0}]


async def test_stops_at_once_when_stop_is_set(mock: aioresponses, client: HaClient) -> None:
    stop = asyncio.Event()
    stop.set()
    assert await run_job(client, stop) == []


async def test_waits_the_interval_between_readings(mock: aioresponses, client: HaClient) -> None:
    stop = asyncio.Event()
    mock.get(SUN_URL, payload=sun(1.0), repeat=True)
    slow = Settings(log_level=logging.INFO, interval=3600)
    values: list[Mapping[str, Any]] = []
    task = asyncio.create_task(track_elevation(slow, client, stop, values.append))
    await asyncio.sleep(0.05)
    assert values == [{"elevation": 1.0}]
    stop.set()
    await asyncio.wait_for(task, timeout=1)


@pytest.mark.parametrize("status", [502, 404])
async def test_transient_errors_are_retried(
    mock: aioresponses, client: HaClient, caplog: pytest.LogCaptureFixture, status: int
) -> None:
    caplog.set_level(logging.INFO)
    stop = asyncio.Event()
    mock.get(SUN_URL, status=status, body="Bad Gateway")
    mock.get(SUN_URL, payload=sun(5.5), callback=stop_after(stop, 1))
    assert await run_job(client, stop) == [{"elevation": 5.5}]
    assert "Could not read sun.sun" in caplog.text


async def test_connection_errors_are_retried(
    mock: aioresponses, client: HaClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    stop = asyncio.Event()
    mock.get(SUN_URL, exception=aiohttp.ClientConnectionError("Core restarting"))
    mock.get(SUN_URL, payload=sun(-3.0), callback=stop_after(stop, 1))
    assert await run_job(client, stop) == [{"elevation": -3.0}]
    assert "Could not read sun.sun" in caplog.text


@pytest.mark.parametrize("body", [sun(None), sun("high"), {"entity_id": "sun.sun"}, sun(True)])
async def test_a_missing_elevation_is_skipped(
    mock: aioresponses, client: HaClient, caplog: pytest.LogCaptureFixture, body: Any
) -> None:
    caplog.set_level(logging.INFO)
    stop = asyncio.Event()
    mock.get(SUN_URL, payload=body)
    mock.get(SUN_URL, payload=sun(7), callback=stop_after(stop, 1))
    assert await run_job(client, stop) == [{"elevation": 7.0}]
    assert "has no numeric elevation" in caplog.text


@pytest.mark.parametrize("status", [401, 403])
async def test_a_refusal_is_fatal(mock: aioresponses, client: HaClient, status: int) -> None:
    mock.get(SUN_URL, status=status, body="Unauthorized")
    with pytest.raises(HaApiError) as err:
        await run_job(client, asyncio.Event())
    assert err.value.status == status


async def test_no_token_is_fatal(mock: aioresponses) -> None:
    async with HaClient(base_url=BASE, token="", supervisor_socket="") as client:
        with pytest.raises(HaApiError, match="SUPERVISOR_TOKEN is not set"):
            await run_job(client, asyncio.Event())


INFO = {"slug": "local_sun-elevation", "name": "Sun elevation", "version": "0.1.0", "url": None}
BROKER = {"host": "core-mosquitto", "port": 1883, "username": "u", "password": "p"}
STATE_TOPIC = "local_sun-elevation/state"


async def test_run_publishes_the_elevation_and_serves_it(
    mock: aioresponses, monkeypatch: pytest.MonkeyPatch
) -> None:
    clients: list[FakeMqtt] = []
    served: list[Any] = []

    def connect(**options: Any) -> FakeMqtt:
        clients.append(FakeMqtt(**options))
        return clients[-1]

    async def serve(web_app: Any) -> None:
        served.append(web_app)
        await asyncio.Event().wait()

    monkeypatch.setattr(app, "run_mqtt", functools.partial(mqtt.run_mqtt, connect=connect))
    monkeypatch.setattr(app.web, "serve", serve)
    mock.get(f"{BASE}/addons/self/info", payload={"result": "ok", "data": INFO})
    mock.get(f"{BASE}/services/mqtt", payload={"result": "ok", "data": BROKER})
    mock.get(SUN_URL, payload=sun(21.5), repeat=True)
    stop = asyncio.Event()
    async with HaClient(base_url=BASE, token="t", supervisor_socket="") as client:
        slow = Settings(log_level=logging.INFO, interval=3600)
        task = asyncio.create_task(app.run(slow, client, stop))
        for _ in range(200):  # until a state has been published
            if clients and any(t == STATE_TOPIC for t, *_ in clients[0].published):
                break
            await asyncio.sleep(0.01)
        stop.set()
        await asyncio.wait_for(task, timeout=2)
    options = clients[0].options
    assert options["identifier"] == INFO["slug"]
    assert options["hostname"] == "core-mosquitto"
    assert options["will"].topic == "local_sun-elevation/availability"
    states = [payload for topic, payload, *_ in clients[0].published if topic == STATE_TOPIC]
    assert json.loads(states[-1]) == {"elevation": 21.5}
    assert served[0][LATEST] == {"elevation": 21.5}


async def test_run_stops_when_there_is_no_broker(mock: aioresponses) -> None:
    mock.get(f"{BASE}/addons/self/info", payload={"result": "ok", "data": INFO})
    mock.get(
        f"{BASE}/services/mqtt",
        status=400,
        payload={"result": "error", "message": "Service not enabled"},
    )
    async with HaClient(base_url=BASE, token="t", supervisor_socket="") as client:
        with pytest.raises(HaApiError, match="No MQTT broker available"):
            await app.run(SETTINGS, client, asyncio.Event())
