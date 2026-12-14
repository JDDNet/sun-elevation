"""The app's options, read once at startup into one typed object.

The Supervisor validates the options against `schema` in config.yaml and
writes them to /data/options.json before every start. Options only change on
save plus restart, so nothing here watches the file.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

OPTIONS_PATH = Path("/data/options.json")

TRACE = 5
NOTICE = 25
logging.addLevelName(TRACE, "TRACE")
logging.addLevelName(NOTICE, "NOTICE")

# The `log_level` option's values (schema: list(trace|...|fatal)) mapped onto
# `logging` levels.
LOG_LEVELS: dict[str, int] = {
    "trace": TRACE,
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "notice": NOTICE,
    "warning": logging.WARNING,
    "error": logging.ERROR,
    "fatal": logging.CRITICAL,
}


class SettingsError(Exception):
    """The options file is missing or holds a value the app cannot use."""


@dataclass(frozen=True)
class Settings:
    """Every option the app reads, typed. Add a field per option."""

    log_level: int
    interval: int = 60  # seconds between readings of sun.sun

    @classmethod
    def load(cls, path: Path = OPTIONS_PATH) -> Settings:
        """Read and check the options file; raise SettingsError on bad input."""
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as err:
            raise SettingsError(f"{path} does not exist") from err
        except (OSError, ValueError) as err:
            raise SettingsError(f"{path} is not readable JSON: {err}") from err
        if not isinstance(raw, dict):
            raise SettingsError(f"{path} must hold a JSON object")
        return cls(log_level=_log_level(raw), interval=_interval(raw))


def _log_level(raw: dict[str, Any]) -> int:
    value = raw.get("log_level", "info")
    if not isinstance(value, str) or value not in LOG_LEVELS:
        choices = ", ".join(LOG_LEVELS)
        raise SettingsError(f"log_level is {value!r}, expected one of: {choices}")
    return LOG_LEVELS[value]


INTERVAL_MIN, INTERVAL_MAX = 10, 3600


def _interval(raw: dict[str, Any]) -> int:
    value = raw.get("interval", 60)
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not INTERVAL_MIN <= value <= INTERVAL_MAX
    ):
        raise SettingsError(
            f"interval is {value!r}, expected a whole number of seconds"
            f" from {INTERVAL_MIN} to {INTERVAL_MAX}"
        )
    return value
