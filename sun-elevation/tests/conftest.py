"""Fixtures shared by the tests.

`mock` fakes HTTP calls with aioresponses. aioresponses 0.7.9, the newest
release, omits the `stream_writer` argument that aiohttp 3.14 made required
(pnuckowski/aioresponses#288), so the fixture patches it in. Delete
`_ClientResponse` and the patch once a release ships that fix.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from unittest.mock import Mock

import aioresponses.core
import pytest
from aiohttp import ClientResponse
from aioresponses import aioresponses as Aioresponses


class _ClientResponse(ClientResponse):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("stream_writer", Mock(output_size=0))
        super().__init__(*args, **kwargs)


@pytest.fixture
def mock(monkeypatch: pytest.MonkeyPatch) -> Iterator[Aioresponses]:
    monkeypatch.setattr(aioresponses.core, "ClientResponse", _ClientResponse)
    with Aioresponses() as m:
        yield m
