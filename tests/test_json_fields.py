"""Keep --json field names stable."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from leaveby.cli import app
from leaveby.output import (
    ARRIVE_BY_JSON_FIELDS,
    CALENDAR_JSON_FIELDS,
    ERROR_JSON_FIELDS,
)

runner = CliRunner()
PLAIN_ENV = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "80"}
WEEKDAY = "2026-12-21"
FEED = str(Path(__file__).parent / "fixtures" / "gtfs")
CALENDAR = str(Path(__file__).parent / "fixtures" / "classes.ics")


def test_arrive_by_json_uses_stable_field_names() -> None:
    result = runner.invoke(
        app,
        [
            "DBRK",
            "RICH",
            "--arrive-by",
            "15:20",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
            "--json",
        ],
        env=dict(PLAIN_ENV),
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert tuple(sorted(payload)) == tuple(sorted(ARRIVE_BY_JSON_FIELDS))
    assert payload["leave_by"] == "15:03:00"
    assert payload["origin"]["stop_id"] == "DBRK"
    assert payload["recommended"]["legs"][0]["type"] == "ride"


def test_calendar_json_uses_stable_field_names() -> None:
    result = runner.invoke(
        app,
        [
            "--calendar",
            CALENDAR,
            "--from",
            "RICH",
            "--to",
            "DBRK",
            "--date",
            WEEKDAY,
            "--now",
            "14:00",
            "--feed",
            FEED,
            "--json",
        ],
        env=dict(PLAIN_ENV),
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert tuple(sorted(payload)) == tuple(sorted(CALENDAR_JSON_FIELDS))
    assert payload["events"]
    event = payload["events"][0]
    assert set(event) >= {"end", "leave_by", "plan", "start", "summary"}


def test_json_error_uses_stable_field_name() -> None:
    result = runner.invoke(
        app,
        [
            "EMBR",
            "RICH",
            "--arrive-by",
            "14:00",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
            "--json",
        ],
        env=dict(PLAIN_ENV),
    )
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert tuple(payload) == ERROR_JSON_FIELDS
