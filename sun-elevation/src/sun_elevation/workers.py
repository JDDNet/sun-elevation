"""Run the app's long-lived jobs side by side."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any


async def race(*jobs: Coroutine[Any, Any, Any]) -> None:
    """Run `jobs` together until the first one ends, then cancel the rest.

    The first job to end decides the outcome: its error is re-raised, a normal
    return just returns. Pass `stop.wait()` as one job to end on S6's stop.
    """
    tasks = [asyncio.ensure_future(job) for job in jobs]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    for task in done:
        if not task.cancelled() and (error := task.exception()) is not None:
            raise error
