"""workers.race: the first job to end stops the others."""

from __future__ import annotations

import asyncio

import pytest

from sun_elevation.workers import race


async def test_stop_cancels_the_other_jobs() -> None:
    stop = asyncio.Event()
    cancelled = asyncio.Event()

    async def forever() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    stop.set()
    await race(stop.wait(), forever())
    assert cancelled.is_set()


async def test_a_failing_job_raises_and_stops_the_rest() -> None:
    stop = asyncio.Event()

    async def broken() -> None:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        await race(stop.wait(), broken())


async def test_being_cancelled_cancels_every_job() -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def job() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    outer = asyncio.create_task(race(job()))
    await started.wait()
    outer.cancel()
    with pytest.raises(asyncio.CancelledError):
        await outer
    assert cancelled.is_set()
