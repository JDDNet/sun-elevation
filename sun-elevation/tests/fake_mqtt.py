"""A stand-in for aiomqtt.Client: records publishes, replays scripted messages."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import aiomqtt


class FakeMqtt:
    def __init__(self, **options: Any) -> None:
        self.options = options
        self.published: list[tuple[str, Any, int, bool]] = []
        self.subscribed: list[str] = []
        self.inbox: asyncio.Queue[aiomqtt.Message] = asyncio.Queue()

    async def __aenter__(self) -> FakeMqtt:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def publish(
        self, topic: str, payload: Any = None, qos: int = 0, retain: bool = False, **_: Any
    ) -> None:
        self.published.append((topic, payload, qos, retain))

    async def subscribe(self, topic: str, qos: int = 0, **_: Any) -> None:
        self.subscribed.append(topic)

    def receive(self, topic: str, payload: bytes) -> None:
        """Script an incoming message."""
        self.inbox.put_nowait(aiomqtt.Message(topic, payload, 0, False, 0, None))

    @property
    def messages(self) -> AsyncIterator[aiomqtt.Message]:
        return self._messages()

    async def _messages(self) -> AsyncIterator[aiomqtt.Message]:
        while True:
            yield await self.inbox.get()
