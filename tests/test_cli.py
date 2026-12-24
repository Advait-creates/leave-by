"""CLI tests for help, version, arrive-by queries, and snapshots."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from leaveby import __version__
from leaveby.cli import app
from snapshot_helpers import assert_snapshot, plain_text

runner = CliRunner()
PLAIN_ENV = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "80"}
WEEKDAY = "2026-12-21"
FEED = str(Path(__file__).parent / "fixtures" / "gtfs")


def _invoke(args: list[str], env: dict[str, str] | None = None) -> Result:
    merged = dict(PLAIN_ENV)
    if env:
        merged.update(env)
    return runner.invoke(app, args, env=merged)


def _query(*extra: str) -> list[str]:
    return [
        "DBRK",
        "RICH",
        "--arrive-by",
        "15:20",
        "--date",
        WEEKDAY,
        "--feed",
        FEED,
        *extra,
    ]


def test_help() -> None:
    result = _invoke(["--help"])
    stdout = plain_text(result.stdout)
    assert result.exit_code == 0
    assert "Usage" in stdout
    assert "--version" in stdout
    assert "--arrive-by" in stdout
    assert "--json" in stdout
    assert "leave-by fetch" in stdout
    assert "leave-by serve" in stdout
    assert "Examples:" in stdout
    assert "leave-by DBRK RICH --arrive-by 15:20" in stdout
    assert "37.8715,-122.2681 RICH" in stdout
    assert "--origin-lat 37.8715 --origin-lon -122.2681" in stdout
    assert "--json" in stdout
    assert "--calendar tests/fixtures/classes.ics" in stdout


def test_version() -> None:
    result = _invoke(["--version"])
    stdout = plain_text(result.stdout)
    assert result.exit_code == 0
    assert __version__ in stdout


def test_text_snapshot_for_latest_departure() -> None:
    result = _invoke(_query())
    assert result.exit_code == 0
    assert_snapshot("dbrk_rich_text.txt", result.stdout)


def test_json_snapshot_for_latest_departure() -> None:
    result = _invoke(_query("--json"))
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["leave_by"] == "15:03:00"
    assert payload["backup"]["minutes_late"] == 5
    assert_snapshot("dbrk_rich_json.json", result.stdout)


def test_walk_minutes_snapshot() -> None:
    result = _invoke(_query("--walk-min", "8"))
    assert result.exit_code == 0
    stdout = plain_text(result.stdout)
    assert "Leave by 14:55" in stdout
    assert "Walk 8 min to Downtown Berkeley" in stdout
    assert_snapshot("dbrk_rich_walk_text.txt", result.stdout)


def test_destination_walk_changes_the_recommended_train() -> None:
    result = _invoke(_query("--dest-walk-min", "5", "--json"))
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["recommended"]["legs"][0]["trip_id"] == "1965692"
    assert payload["recommended"]["destination_arrival"] == "15:10:00"
    assert payload["backup"]["minutes_late"] > 0


def test_origin_lat_lon_picks_nearest_station_snapshot() -> None:
    result = _invoke(
        [
            "37.8715,-122.2681",
            "RICH",
            "--arrive-by",
            "15:20",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
        ]
    )
    assert result.exit_code == 0
    stdout = plain_text(result.stdout)
    assert "From: Downtown Berkeley (DBRK)" in stdout
    assert "Walk 2 min" in stdout
    assert_snapshot("latlon_dbrk_rich_text.txt", result.stdout)


def test_origin_lat_lon_flags_and_json() -> None:
    result = _invoke(
        [
            "--origin-lat",
            "37.936758",
            "--origin-lon",
            "-122.353047",
            "EMBR",
            "--arrive-by",
            "15:30",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
            "--json",
        ]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["origin"]["stop_id"] == "RICH"
    assert payload["origin"]["distance_m"] == 0
    assert payload["backup"] is None
    assert payload["backup_note"] == "No later train in this feed."
    assert_snapshot("latlon_rich_embr_json.json", result.stdout)


def test_no_backup_text_snapshot() -> None:
    result = _invoke(
        [
            "RICH",
            "EMBR",
            "--arrive-by",
            "15:30",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
        ]
    )
    assert result.exit_code == 0
    stdout = plain_text(result.stdout)
    assert "No later train in this feed." in stdout
    assert_snapshot("rich_embr_no_backup_text.txt", result.stdout)


def test_transfer_backup_snapshot() -> None:
    result = _invoke(
        [
            "DBRK",
            "EMBR",
            "--arrive-by",
            "15:10",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
        ]
    )
    assert result.exit_code == 0
    stdout = plain_text(result.stdout)
    assert "Transfer at MacArthur" in stdout
    assert "17 min after 15:10" in stdout
    assert_snapshot("dbrk_embr_transfer_backup_text.txt", result.stdout)


def test_missing_arrive_by_exits_nonzero() -> None:
    result = _invoke(
        ["DBRK", "RICH", "--date", WEEKDAY, "--feed", FEED]
    )
    assert result.exit_code != 0
    assert "Missing --arrive-by" in plain_text(result.output)


def test_unknown_station_exits_nonzero() -> None:
    result = _invoke(
        [
            "NOPE",
            "RICH",
            "--arrive-by",
            "15:20",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
        ]
    )
    assert result.exit_code != 0
    assert "No stop matching" in plain_text(result.output)


def test_no_itinerary_exits_nonzero() -> None:
    result = _invoke(
        [
            "EMBR",
            "RICH",
            "--arrive-by",
            "14:00",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
        ]
    )
    assert result.exit_code == 1
    assert "No itinerary" in plain_text(result.output)


def test_weekend_has_no_itinerary() -> None:
    result = _invoke(
        [
            "DBRK",
            "RICH",
            "--arrive-by",
            "15:20",
            "--date",
            "2026-12-19",
            "--feed",
            FEED,
        ]
    )
    assert result.exit_code == 1
    assert "No itinerary" in plain_text(result.output)


def test_invalid_date_and_time_exit_nonzero() -> None:
    bad_time = _invoke(
        [
            "DBRK",
            "RICH",
            "--arrive-by",
            "nope",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
        ]
    )
    assert bad_time.exit_code != 0
    assert "Invalid --arrive-by" in plain_text(bad_time.output)

    bad_date = _invoke(
        [
            "DBRK",
            "RICH",
            "--arrive-by",
            "15:20",
            "--date",
            "12/21/2026",
            "--feed",
            FEED,
        ]
    )
    assert bad_date.exit_code != 0
    assert "Invalid --date" in plain_text(bad_date.output)


def test_json_error_for_missing_itinerary() -> None:
    result = _invoke(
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
        ]
    )
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert "No itinerary" in payload["error"]


def test_feed_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEAVE_BY_FEED", FEED)
    result = _invoke(
        ["DBRK", "RICH", "--arrive-by", "15:20", "--date", WEEKDAY]
    )
    assert result.exit_code == 0
    assert "Leave by 15:03" in plain_text(result.stdout)


def test_zip_feed(fixture_zip: Path) -> None:
    result = _invoke(
        [
            "berkeley",
            "richmond",
            "--arrive-by",
            "15:20",
            "--date",
            WEEKDAY,
            "--feed",
            str(fixture_zip),
        ]
    )
    assert result.exit_code == 0
    assert "Downtown Berkeley" in plain_text(result.stdout)


def test_default_date_uses_today(monkeypatch: pytest.MonkeyPatch) -> None:
    class FrozenDate(date):
        @classmethod
        def today(cls) -> date:
            return date(2026, 12, 21)

    monkeypatch.setattr("leaveby.service.date", FrozenDate)
    result = _invoke(
        ["DBRK", "RICH", "--arrive-by", "15:20", "--feed", FEED]
    )
    assert result.exit_code == 0
    assert "Date: 2026-12-21" in plain_text(result.stdout)


def test_station_name_lookup() -> None:
    result = _invoke(
        [
            "berkeley",
            "richmond",
            "--arrive-by",
            "15:20",
            "--date",
            WEEKDAY,
            "--feed",
            FEED,
        ]
    )
    assert result.exit_code == 0
    assert "From: Downtown Berkeley (DBRK)" in plain_text(result.stdout)
