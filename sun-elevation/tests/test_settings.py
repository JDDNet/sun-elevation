"""Settings: read a temp options file the way the Supervisor writes it."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import pytest

from sun_elevation.__main__ import main
from sun_elevation.settings import NOTICE, TRACE, Settings, SettingsError


def write_options(tmp_path: Path, options: object) -> Path:
    path = tmp_path / "options.json"
    path.write_text(json.dumps(options), encoding="utf-8")
    return path


def test_load_reads_log_level(tmp_path: Path) -> None:
    settings = Settings.load(write_options(tmp_path, {"log_level": "debug"}))
    assert settings.log_level == logging.DEBUG


@pytest.mark.parametrize(
    ("name", "level"),
    [
        ("trace", TRACE),
        ("info", logging.INFO),
        ("notice", NOTICE),
        ("fatal", logging.CRITICAL),
    ],
)
def test_every_schema_level_maps_onto_logging(tmp_path: Path, name: str, level: int) -> None:
    assert Settings.load(write_options(tmp_path, {"log_level": name})).log_level == level


def test_missing_log_level_defaults_to_info(tmp_path: Path) -> None:
    assert Settings.load(write_options(tmp_path, {})).log_level == logging.INFO


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('{"log_level": "loud"}', "log_level is 'loud'"),
        ('{"log_level": ["info"]}', "log_level is ['info']"),
        ("[]", "must hold a JSON object"),
        ("{not json", "not readable JSON"),
    ],
)
def test_bad_input_raises(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "options.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(SettingsError, match=re.escape(message)):
        Settings.load(path)


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="does not exist"):
        Settings.load(tmp_path / "absent.json")


def test_main_fails_fast_with_a_clear_log_line(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = write_options(tmp_path, {"log_level": "loud"})
    assert main(path) == 1
    assert "Invalid options, not starting: log_level is 'loud'" in caplog.text


def test_interval_defaults_to_60(tmp_path: Path) -> None:
    assert Settings.load(write_options(tmp_path, {})).interval == 60


def test_load_reads_interval(tmp_path: Path) -> None:
    assert Settings.load(write_options(tmp_path, {"interval": 300})).interval == 300


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (9, "interval is 9"),
        (3601, "interval is 3601"),
        ("60", "interval is '60'"),
        (True, "interval is True"),
        (60.5, "interval is 60.5"),
    ],
)
def test_bad_interval_raises(tmp_path: Path, value: object, message: str) -> None:
    with pytest.raises(SettingsError, match=re.escape(message)):
        Settings.load(write_options(tmp_path, {"interval": value}))
