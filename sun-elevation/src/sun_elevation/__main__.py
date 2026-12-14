"""Entry point, started by the S6 `run` script as `python3 -m <package>`."""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from pathlib import Path

import aiohttp

from . import app
from .ha_client import HaApiError, HaClient
from .settings import OPTIONS_PATH, Settings, SettingsError

_LOGGER = logging.getLogger(__package__)


def main(options_path: Path = OPTIONS_PATH) -> int:
    """Load the options, then run the app until S6 stops it. Returns the exit code."""
    logging.basicConfig(
        format="%(asctime)s %(levelname)s (%(name)s) %(message)s",
        level=logging.INFO,
    )
    try:
        settings = Settings.load(options_path)
    except SettingsError as err:
        _LOGGER.critical("Invalid options, not starting: %s", err)
        return 1
    logging.getLogger().setLevel(settings.log_level)
    try:
        asyncio.run(_serve(settings))
    except (HaApiError, aiohttp.ClientError) as err:
        _LOGGER.critical("Stopping after a failed call: %s", err)
        return 1
    return 0


async def _serve(settings: Settings) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    async with HaClient() as client:
        await app.run(settings, client, stop)
    _LOGGER.info("Stopped")


if __name__ == "__main__":
    sys.exit(main())
