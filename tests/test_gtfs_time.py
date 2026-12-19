"""Tests for GTFS time parsing, including times after midnight."""

import pytest

from leaveby.gtfs import GtfsLoadError, format_gtfs_time, parse_gtfs_time


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("00:00:00", 0),
        ("14:57:00", 14 * 3600 + 57 * 60),
        ("23:59:59", 23 * 3600 + 59 * 60 + 59),
        ("24:00:00", 24 * 3600),
        ("25:10:00", 25 * 3600 + 10 * 60),
        ("27:03:04", 27 * 3600 + 3 * 60 + 4),
        (" 08:05:09 ", 8 * 3600 + 5 * 60 + 9),
    ],
)
def test_parse_gtfs_time(value: str, seconds: int) -> None:
    assert parse_gtfs_time(value) == seconds


@pytest.mark.parametrize(
    "value",
    ["", "12:00", "12:00:00:00", "aa:00:00", "12:60:00", "12:00:60", "-1:00:00"],
)
def test_parse_gtfs_time_rejects_invalid_values(value: str) -> None:
    with pytest.raises(GtfsLoadError):
        parse_gtfs_time(value)


def test_format_gtfs_time_round_trip() -> None:
    assert format_gtfs_time(parse_gtfs_time("25:10:00")) == "25:10:00"
    assert format_gtfs_time(0) == "00:00:00"
