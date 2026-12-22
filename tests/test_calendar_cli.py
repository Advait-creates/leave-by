"""CLI tests for calendar mode against the vendored fixtures."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner, Result

from leaveby.cli import app
from snapshot_helpers import plain_text

runner = CliRunner()
PLAIN_ENV = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "80"}
WEEKDAY = "2026-12-21"
FEED = str(Path(__file__).parent / "fixtures" / "gtfs")
CALENDAR = str(Path(__file__).parent / "fixtures" / "classes.ics")


def _invoke(args: list[str]) -> Result:
    return runner.invoke(app, args, env=dict(PLAIN_ENV))


def _calendar_query(*extra: str) -> list[str]:
    return [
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
        *extra,
    ]


def test_help_mentions_calendar() -> None:
    result = _invoke(["--help"])
    stdout = plain_text(result.stdout)
    assert result.exit_code == 0
    assert "--calendar" in stdout
    assert "--from" in stdout
    assert "--to" in stdout
    assert "--now" in stdout


def test_calendar_lists_remaining_classes_and_leave_by_times() -> None:
    result = _invoke(_calendar_query())
    stdout = plain_text(result.stdout)
    assert result.exit_code == 0
    assert "Remaining classes on 2026-12-21" in stdout
    assert "From: Richmond (RICH)" in stdout
    assert "To: Downtown Berkeley (DBRK)" in stdout
    assert "15:20  CS 61A Lecture" in stdout
    assert "16:10  Physics 7A, Discussion section 12" in stdout
    assert "Campus reading day" not in stdout
    assert "Math 1A" not in stdout
    assert "Tuesday seminar" not in stdout
    assert "Leave by" in stdout


def test_utc_class_leave_by_matches_arrive_by() -> None:
    calendar = _invoke(_calendar_query("--json"))
    assert calendar.exit_code == 0
    payload = json.loads(calendar.stdout)
    lecture = next(
        event
        for event in payload["events"]
        if event["summary"] == "CS 61A Lecture"
    )
    assert lecture["start"] == "15:20:00"

    arrive = _invoke(
        [
            "RICH",
            "DBRK",
            "--arrive-by",
            "15:20",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
            "--json",
        ]
    )
    assert arrive.exit_code == 0
    plan = json.loads(arrive.stdout)
    assert lecture["leave_by"] == plan["leave_by"]
    assert lecture["plan"]["recommended"]["departure"] == plan["leave_by"]


def test_walk_minutes_match_arrive_by() -> None:
    calendar = _invoke(_calendar_query("--walk-min", "8", "--json"))
    arrive = _invoke(
        [
            "RICH",
            "DBRK",
            "--arrive-by",
            "15:20",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
            "--walk-min",
            "8",
            "--json",
        ]
    )
    assert calendar.exit_code == 0
    assert arrive.exit_code == 0
    lecture = next(
        event
        for event in json.loads(calendar.stdout)["events"]
        if event["summary"] == "CS 61A Lecture"
    )
    plan = json.loads(arrive.stdout)
    assert lecture["leave_by"] == plan["leave_by"]


def test_all_day_event_is_ignored_in_cli_output() -> None:
    result = _invoke(_calendar_query())
    stdout = plain_text(result.stdout)
    assert result.exit_code == 0
    assert "reading day" not in stdout.lower()


def test_no_remaining_classes_prints_empty_message() -> None:
    result = _invoke(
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
            "18:00",
            "--feed",
            FEED,
        ]
    )
    stdout = plain_text(result.stdout)
    assert result.exit_code == 0
    assert stdout == "No remaining classes on 2026-12-21.\n"


def test_no_remaining_classes_json() -> None:
    result = _invoke(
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
            "18:00",
            "--feed",
            FEED,
            "--json",
        ]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["events"] == []
    assert payload["message"] == "No remaining classes on 2026-12-21."


def test_calendar_origin_coordinates() -> None:
    result = _invoke(
        [
            "--calendar",
            CALENDAR,
            "--from",
            "37.936758,-122.353047",
            "--to",
            "DBRK",
            "--date",
            WEEKDAY,
            "--now",
            "14:00",
            "--feed",
            FEED,
        ]
    )
    stdout = plain_text(result.stdout)
    assert result.exit_code == 0
    assert "From: Richmond (RICH)" in stdout


def test_missing_calendar_file_exits_nonzero() -> None:
    result = _invoke(
        [
            "--calendar",
            "missing.ics",
            "--from",
            "RICH",
            "--to",
            "DBRK",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
        ]
    )
    assert result.exit_code != 0
    assert "Calendar file not found" in plain_text(result.output)
