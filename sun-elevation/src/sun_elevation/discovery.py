"""Home Assistant MQTT discovery: one device whose entities this app publishes.

Uses device discovery: a single retained config message on
`homeassistant/device/<object_id>/config` lists every entity (component). The
entities share one JSON state topic and one availability topic, which the
broker sets to `offline` through the will when the app drops off.
https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any

import aiomqtt

_LOGGER = logging.getLogger(__name__)

DISCOVERY_PREFIX = "homeassistant"  # Home Assistant's default; users rarely change it
BIRTH_TOPIC = f"{DISCOVERY_PREFIX}/status"  # Home Assistant publishes "online" here on start
ONLINE, OFFLINE = "online", "offline"


@dataclass(frozen=True)
class Entity:
    """One entity of the device; its value is `key` in the JSON state payload."""

    key: str  # component ID, unique within the device: [a-zA-Z0-9_-]
    platform: str  # sensor, binary_sensor, ...
    name: str | None  # None: the entity is the device's main feature, named after it
    # device_class, unit_of_measurement, state_class, icon, ...
    options: Mapping[str, Any] = field(default_factory=dict)
    # True: Home Assistant deletes this entity. Remove the Entity a release later.
    retired: bool = False


@dataclass(frozen=True)
class Device:
    """The app as one Home Assistant device; `object_id` is the app ID."""

    object_id: str
    name: str
    version: str
    url: str | None
    entities: tuple[Entity, ...]

    @property
    def config_topic(self) -> str:
        return f"{DISCOVERY_PREFIX}/device/{self.object_id}/config"

    @property
    def state_topic(self) -> str:
        return f"{self.object_id}/state"

    @property
    def availability_topic(self) -> str:
        return f"{self.object_id}/availability"

    def config(self) -> dict[str, Any]:
        """The device discovery payload."""
        origin = {"name": self.name, "sw_version": self.version}
        if self.url:
            origin["support_url"] = self.url
        return {
            "device": {
                "identifiers": [self.object_id],
                "name": self.name,
                "sw_version": self.version,
            },
            "origin": origin,
            "availability_topic": self.availability_topic,
            "state_topic": self.state_topic,
            "components": {entity.key: self._component(entity) for entity in self.entities},
        }

    def _component(self, entity: Entity) -> dict[str, Any]:
        if entity.retired:
            return {"platform": entity.platform}  # platform alone removes the component
        return {
            "platform": entity.platform,
            "name": entity.name,
            "unique_id": f"{self.object_id}_{entity.key}",
            "value_template": f"{{{{ value_json.{entity.key} }}}}",
            **entity.options,
        }

    def will(self) -> aiomqtt.Will:
        """Pass to the client: the broker marks the entities unavailable when the app drops."""
        return aiomqtt.Will(self.availability_topic, OFFLINE, qos=1, retain=True)


async def announce(mqtt: aiomqtt.Client, device: Device) -> None:
    """Publish the config (retained) and mark the device online."""
    await mqtt.publish(device.config_topic, json.dumps(device.config()), qos=1, retain=True)
    await mqtt.publish(device.availability_topic, ONLINE, qos=1, retain=True)


async def publish_state(mqtt: aiomqtt.Client, device: Device, values: Mapping[str, Any]) -> None:
    """Publish every entity's value, e.g. {"elevation": 12.3}. Retained, so a restarted
    Home Assistant gets the last value at once."""
    await mqtt.publish(device.state_topic, json.dumps(values), qos=1, retain=True)


async def remove_device(mqtt: aiomqtt.Client, device: Device) -> None:
    """Delete the device and all its entities from Home Assistant (empty retained config)."""
    await mqtt.publish(device.config_topic, b"", qos=1, retain=True)


async def stay_discovered(
    mqtt: aiomqtt.Client,
    device: Device,
    latest: Callable[[], Mapping[str, Any] | None],
) -> None:
    """Announce now and again whenever Home Assistant restarts; mark offline on stop.

    `latest()` returns the current values (or None before the first reading),
    republished after each announcement. Runs until cancelled.
    """
    await mqtt.subscribe(BIRTH_TOPIC, qos=1)
    try:
        await _announce_with_state(mqtt, device, latest)
        async for message in mqtt.messages:
            if message.topic.matches(BIRTH_TOPIC) and message.payload == ONLINE.encode():
                _LOGGER.debug("Home Assistant restarted; announcing %s again", device.object_id)
                await _announce_with_state(mqtt, device, latest)
    finally:
        # The will fires only on an unclean drop; a requested stop says so itself.
        with suppress(aiomqtt.MqttError):
            await mqtt.publish(device.availability_topic, OFFLINE, qos=1, retain=True)


async def _announce_with_state(
    mqtt: aiomqtt.Client, device: Device, latest: Callable[[], Mapping[str, Any] | None]
) -> None:
    await announce(mqtt, device)
    if (values := latest()) is not None:
        await publish_state(mqtt, device, values)
