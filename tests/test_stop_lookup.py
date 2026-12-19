"""Tests for station abbreviation, stop id, and name lookup."""

from pathlib import Path

import pytest

from gtfs_helpers import write_feed
from leaveby.gtfs import (
    AmbiguousStopError,
    StopNotFoundError,
    find_stops,
    load_feed,
    lookup_stop,
)
from leaveby.models import Feed


@pytest.fixture
def feed(fixture_dir: Path) -> Feed:
    return load_feed(fixture_dir)


@pytest.mark.parametrize("query", ["DBRK", "dbrk", "Dbrk"])
def test_lookup_by_station_abbreviation(feed: Feed, query: str) -> None:
    stop = lookup_stop(feed, query)
    assert stop.stop_id == "DBRK"
    assert stop.is_station
    assert stop.stop_name == "Downtown Berkeley"


@pytest.mark.parametrize(
    ("query", "stop_id"),
    [("EMBR", "EMBR"), ("embr", "EMBR"), ("MCAR", "MCAR"), ("rich", "RICH")],
)
def test_lookup_other_station_ids(feed: Feed, query: str, stop_id: str) -> None:
    stop = lookup_stop(feed, query)
    assert stop.stop_id == stop_id
    assert stop.is_station


def test_lookup_platform_id_returns_that_platform(feed: Feed) -> None:
    stop = lookup_stop(feed, "R20-1")
    assert stop.stop_id == "R20-1"
    assert stop.parent_station == "DBRK"


@pytest.mark.parametrize(
    ("query", "stop_id"),
    [
        ("Downtown Berkeley", "DBRK"),
        ("downtown berkeley", "DBRK"),
        ("berkeley", "DBRK"),
        ("macarthur", "MCAR"),
        ("MacArthur", "MCAR"),
        ("embarcadero", "EMBR"),
        ("Richmond", "RICH"),
    ],
)
def test_lookup_by_station_name(feed: Feed, query: str, stop_id: str) -> None:
    stop = lookup_stop(feed, query)
    assert stop.stop_id == stop_id
    assert stop.is_station


def test_name_lookup_prefers_parent_station_over_platforms(feed: Feed) -> None:
    matches = find_stops(feed, "Downtown Berkeley")
    assert [stop.stop_id for stop in matches] == ["DBRK"]
    platform_names = {
        stop.stop_name for stop in feed.child_stops("DBRK")
    }
    assert platform_names == {"Downtown Berkeley"}


def test_lookup_missing_stop(feed: Feed) -> None:
    with pytest.raises(StopNotFoundError, match="No stop matching"):
        lookup_stop(feed, "12th Street")


def test_lookup_empty_query(feed: Feed) -> None:
    with pytest.raises(StopNotFoundError, match="empty"):
        lookup_stop(feed, "   ")


def test_lookup_ambiguous_partial_name(tmp_path: Path) -> None:
    write_feed(
        tmp_path / "berkeley",
        stops=(
            "DBRK,,Downtown Berkeley,,37.87,-122.27,DBRK,,1,,\n"
            "NBRK,,North Berkeley,,37.87,-122.28,NBRK,,1,,\n"
            "R20-1,,Downtown Berkeley,,37.87,-122.27,DBRK,,0,DBRK,1\n"
            "N10-1,,North Berkeley,,37.87,-122.28,NBRK,,0,NBRK,1\n"
        ),
        stop_times="T1,15:00:00,15:00:00,R20-1,1,,,,\n",
    )
    feed = load_feed(tmp_path / "berkeley")
    with pytest.raises(AmbiguousStopError) as exc_info:
        lookup_stop(feed, "berkeley")
    match_ids = {stop.stop_id for stop in exc_info.value.matches}
    assert match_ids == {"DBRK", "NBRK"}

    downtown = lookup_stop(feed, "Downtown Berkeley")
    assert downtown.stop_id == "DBRK"


def test_lookup_works_on_zip_loaded_feed(fixture_zip: Path) -> None:
    feed = load_feed(fixture_zip)
    stop = lookup_stop(feed, "berkeley")
    assert stop.stop_id == "DBRK"
    assert stop.is_station
