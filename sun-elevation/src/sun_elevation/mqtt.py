"""The MQTT broker the Supervisor hands out, and a connection that comes back.

config.yaml asks for it with `services: [mqtt:need]`; the Supervisor then
answers GET /services/mqtt with the broker's address and credentials made for
this app. No `hassio_api` is needed.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import aiomqtt

from .ha_client import HaApiError, HaClient

_LOGGER = logging.getLogger(__name__)

Session = Callable[[aiomqtt.Client], Awaitable[None]]


@dataclass(frozen=True)
class MqttBroker:
    """GET /services/mqtt `data`, typed."""

    host: str
    port: int
    username: str | None = None
    password: str | None = None
    ssl: bool = False
    protocol: str = "3.1.1"

    @classmethod
    def from_service(cls, data: dict[str, Any]) -> MqttBroker:
        return cls(
            host=data["host"],
            port=int(data["port"]),
            username=data.get("username") or None,
            password=data.get("password") or None,
            ssl=bool(data.get("ssl", False)),
            protocol=str(data.get("protocol", "3.1.1")),
        )


async def fetch_broker(client: HaClient) -> MqttBroker:
    """Ask the Supervisor for the broker; raise HaApiError with a fix when there is none."""
    try:
        data = await client.supervisor("GET", "/services/mqtt")
    except HaApiError as err:
        raise HaApiError(
            f"No MQTT broker available ({err}). Install and start the Mosquitto broker app.",
            err.status,
        ) from err
    return MqttBroker.from_service(data)


def client_options(
    broker: MqttBroker, *, identifier: str, will: aiomqtt.Will | None = None
) -> dict[str, Any]:
    """Keyword arguments for aiomqtt.Client."""
    return {
        "hostname": broker.host,
        "port": broker.port,
        "username": broker.username,
        "password": broker.password,
        "identifier": identifier,
        "protocol": aiomqtt.ProtocolVersion.V31
        if broker.protocol == "3.1"
        else aiomqtt.ProtocolVersion.V311,
        "will": will,
        "tls_params": aiomqtt.TLSParameters() if broker.ssl else None,
    }


async def run_mqtt(
    broker: MqttBroker,
    session: Session,
    *,
    identifier: str,
    will: aiomqtt.Will | None = None,
    retry_delay: float = 5.0,
    connect: Callable[..., aiomqtt.Client] = aiomqtt.Client,
) -> None:
    """Connect, run `session(client)`, and reconnect whenever the broker drops.

    Returns when `session` returns; runs until cancelled otherwise. Tests pass
    a fake `connect`.
    """
    while True:
        try:
            async with connect(**client_options(broker, identifier=identifier, will=will)) as mqtt:
                _LOGGER.info("Connected to MQTT broker %s:%d", broker.host, broker.port)
                await session(mqtt)
                return
        except aiomqtt.MqttError as err:
            _LOGGER.warning("MQTT connection lost (%s); retrying in %.0f s", err, retry_delay)
            await asyncio.sleep(retry_delay)
