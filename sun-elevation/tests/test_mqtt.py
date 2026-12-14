"""mqtt: broker lookup through the Supervisor, and reconnecting."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import aiomqtt
import pytest
from aioresponses import aioresponses
from fake_mqtt import FakeMqtt

from sun_elevation.ha_client import HaApiError, HaClient
from sun_elevation.mqtt import MqttBroker, client_options, fetch_broker, run_mqtt

BASE = "http://supervisor"
SERVICE = {
    "addon": "core_mosquitto",
    "host": "core-mosquitto",
    "port": 1883,
    "ssl": False,
    "protocol": "3.1.1",
    "username": "addons",
    "password": "secret",
}


@pytest.fixture
async def client() -> AsyncIterator[HaClient]:
    async with HaClient(base_url=BASE, token="t", supervisor_socket="") as c:
        yield c


async def test_fetch_broker_reads_the_services_api(mock: aioresponses, client: HaClient) -> None:
    mock.get(f"{BASE}/services/mqtt", payload={"result": "ok", "data": SERVICE})
    broker = await fetch_broker(client)
    assert broker == MqttBroker("core-mosquitto", 1883, "addons", "secret", False, "3.1.1")


async def test_no_broker_says_how_to_fix_it(mock: aioresponses, client: HaClient) -> None:
    mock.get(
        f"{BASE}/services/mqtt",
        status=400,
        payload={"result": "error", "message": "Service not enabled"},
    )
    with pytest.raises(HaApiError, match=r"Service not enabled.*Mosquitto broker app"):
        await fetch_broker(client)


def test_client_options_map_protocol_and_tls() -> None:
    plain = client_options(MqttBroker("h", 1883), identifier="me")
    assert plain["protocol"] is aiomqtt.ProtocolVersion.V311
    assert plain["tls_params"] is None
    old_tls = client_options(MqttBroker("h", 8883, ssl=True, protocol="3.1"), identifier="me")
    assert old_tls["protocol"] is aiomqtt.ProtocolVersion.V31
    assert isinstance(old_tls["tls_params"], aiomqtt.TLSParameters)


async def test_run_mqtt_reconnects_after_a_drop() -> None:
    attempts: list[dict[str, Any]] = []
    sessions: list[aiomqtt.Client] = []

    class Flaky(FakeMqtt):
        async def __aenter__(self) -> FakeMqtt:
            if len(attempts) == 1:
                raise aiomqtt.MqttError("Connection refused")
            return self

    def connect(**options: Any) -> FakeMqtt:
        attempts.append(options)
        return Flaky(**options)

    async def session(mqtt: aiomqtt.Client) -> None:
        sessions.append(mqtt)

    await run_mqtt(MqttBroker("h", 1883), session, identifier="me", retry_delay=0, connect=connect)
    assert len(attempts) == 2
    assert len(sessions) == 1
    assert attempts[1]["identifier"] == "me"
