"""Read the sun's elevation from Home Assistant (`sun.sun`) every interval, publish it
as an MQTT discovery sensor, and show it on the ingress page."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from contextlib import suppress
from typing import Any

import aiohttp
import aiomqtt

from . import web
from .discovery import Device, Entity, publish_state, stay_discovered
from .ha_client import HaApiError, HaClient
from .mqtt import fetch_broker, run_mqtt
from .settings import Settings
from .workers import race

_LOGGER = logging.getLogger(__name__)

SUN_ENTITY = "sun.sun"
# 401/403: a missing permission; None: no token. Nothing a retry can fix.
FATAL_STATUSES = frozenset({401, 403, None})

OnValue = Callable[[Mapping[str, Any]], None]

ENTITIES = (
    Entity(
        "elevation",
        "sensor",
        "Elevation",
        {"unit_of_measurement": "°", "state_class": "measurement", "icon": "mdi:weather-sunny"},
    ),
)


async def track_elevation(
    settings: Settings, client: HaClient, stop: asyncio.Event, on_value: OnValue
) -> None:
    """Read `sun.sun` every `settings.interval` seconds until `stop` is set.

    Each reading goes to `on_value({"elevation": <degrees>})`. A refusal (401,
    403, no token) raises; anything Core may recover from is logged and retried.
    """
    while not stop.is_set():
        elevation = await _read_elevation(client)
        if elevation is not None:
            on_value({"elevation": elevation})
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=settings.interval)


async def _read_elevation(client: HaClient) -> float | None:
    try:
        state = await client.core("GET", f"/states/{SUN_ENTITY}")
    except HaApiError as err:
        if err.status in FATAL_STATUSES:
            raise
        _LOGGER.warning("Could not read %s, retrying next interval: %s", SUN_ENTITY, err)
        return None
    except aiohttp.ClientError as err:
        _LOGGER.warning("Could not read %s, retrying next interval: %s", SUN_ENTITY, err)
        return None
    attributes = state.get("attributes") if isinstance(state, dict) else None
    elevation = attributes.get("elevation") if isinstance(attributes, dict) else None
    if not isinstance(elevation, int | float) or isinstance(elevation, bool):
        _LOGGER.warning("%s has no numeric elevation attribute: %r", SUN_ENTITY, attributes)
        return None
    return float(elevation)


async def run(settings: Settings, client: HaClient, stop: asyncio.Event) -> None:
    """Publish the sun's elevation over MQTT and serve the status page until `stop` is set."""
    info = await client.supervisor("GET", "/addons/self/info")
    device = Device(info["slug"], info["name"], info["version"], info.get("url"), ENTITIES)
    broker = await fetch_broker(client)  # no broker: HaApiError, the app logs why and stops
    latest: dict[str, Any] = {}
    changed = asyncio.Event()

    def on_value(values: Mapping[str, Any]) -> None:
        _LOGGER.debug("Sun elevation: %s°", values["elevation"])
        latest.update(values)
        changed.set()

    async def session(mqtt: aiomqtt.Client) -> None:
        async def publish_changes() -> None:
            while True:
                await changed.wait()
                changed.clear()
                await publish_state(mqtt, device, latest)

        await race(stay_discovered(mqtt, device, lambda: latest or None), publish_changes())

    await race(
        stop.wait(),
        run_mqtt(broker, session, identifier=device.object_id, will=device.will()),
        track_elevation(settings, client, stop, on_value),
        web.serve(web.create_app(latest=latest)),
    )
