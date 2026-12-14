"""discovery: payload shape and the announce / birth / offline flow, on a fake client."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import pytest
from fake_mqtt import FakeMqtt

from sun_elevation.discovery import (
    BIRTH_TOPIC,
    Device,
    Entity,
    publish_state,
    remove_device,
    stay_discovered,
)

DEVICE = Device(
    object_id="local_my-app",
    name="My app",
    version="0.1.0",
    url="https://github.com/example/my-app",
    entities=(
        Entity(
            "temperature",
            "sensor",
            "Temperature",
            {"device_class": "temperature", "unit_of_measurement": "°C"},
        ),
    ),
)


def test_config_is_a_device_discovery_payload() -> None:
    assert DEVICE.config_topic == "homeassistant/device/local_my-app/config"
    config = DEVICE.config()
    assert config["device"] == {
        "identifiers": ["local_my-app"],
        "name": "My app",
        "sw_version": "0.1.0",
    }
    assert config["origin"]["name"] == "My app"
    assert config["availability_topic"] == "local_my-app/availability"
    assert config["state_topic"] == "local_my-app/state"
    assert config["components"]["temperature"] == {
        "platform": "sensor",
        "name": "Temperature",
        "unique_id": "local_my-app_temperature",
        "value_template": "{{ value_json.temperature }}",
        "device_class": "temperature",
        "unit_of_measurement": "°C",
    }


def test_a_retired_entity_is_sent_with_its_platform_only() -> None:
    old = Entity("humidity", "sensor", "Humidity", {"unit_of_measurement": "%"}, retired=True)
    device = replace(DEVICE, entities=(*DEVICE.entities, old))
    assert device.config()["components"]["humidity"] == {"platform": "sensor"}
    assert "unique_id" in device.config()["components"]["temperature"]


def test_will_marks_the_device_offline() -> None:
    will = DEVICE.will()
    assert (will.topic, will.payload, will.retain) == (DEVICE.availability_topic, "offline", True)


async def test_state_is_retained_json() -> None:
    mqtt = FakeMqtt()
    await publish_state(mqtt, DEVICE, {"temperature": 21.5})
    assert mqtt.published == [(DEVICE.state_topic, '{"temperature": 21.5}', 1, True)]


async def test_remove_device_clears_the_retained_config() -> None:
    mqtt = FakeMqtt()
    await remove_device(mqtt, DEVICE)
    assert mqtt.published == [(DEVICE.config_topic, b"", 1, True)]


async def test_announces_again_on_birth_and_goes_offline_on_stop() -> None:
    mqtt = FakeMqtt()
    task = asyncio.create_task(stay_discovered(mqtt, DEVICE, lambda: {"temperature": 20.0}))
    await asyncio.sleep(0)
    assert mqtt.subscribed == [BIRTH_TOPIC]
    first = list(mqtt.published)
    assert [topic for topic, *_ in first] == [
        DEVICE.config_topic,
        DEVICE.availability_topic,
        DEVICE.state_topic,
    ]
    assert json.loads(first[0][1]) == DEVICE.config()
    assert all(retain for *_, retain in first)

    mqtt.receive(BIRTH_TOPIC, b"offline")
    mqtt.receive(BIRTH_TOPIC, b"online")
    await asyncio.sleep(0.01)
    assert mqtt.published[3:] == first

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert mqtt.published[-1] == (DEVICE.availability_topic, "offline", 1, True)


async def test_no_state_before_the_first_reading() -> None:
    mqtt = FakeMqtt()
    task = asyncio.create_task(stay_discovered(mqtt, DEVICE, lambda: None))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [topic for topic, *_ in mqtt.published] == [
        DEVICE.config_topic,
        DEVICE.availability_topic,
        DEVICE.availability_topic,
    ]
