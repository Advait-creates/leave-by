"""Leave-by planner tests against the vendored BART fixture."""

from datetime import date
from pathlib import Path

import pytest

from leaveby.gtfs import load_feed, parse_gtfs_time
from leaveby.models import Feed
from leaveby.planner import NoItineraryError, plan_leave_by

WEEKDAY = date(2026, 12, 21)
SATURDAY = date(2026, 12, 19)


@pytest.fixture
def feed(fixture_dir: Path) -> Feed:
    return load_feed(fixture_dir)


def test_latest_on_time_departure_and_late_backup(feed: Feed) -> None:
    plan = plan_leave_by(
        feed,
        "DBRK",
        "RICH",
        WEEKDAY,
        parse_gtfs_time("15:20:00"),
    )
    assert plan.recommended.legs[0].trip.trip_id == "1965394"
    assert plan.leave_by_seconds == parse_gtfs_time("15:03:00")
    assert plan.recommended.arrival_seconds == parse_gtfs_time("15:17:00")
    assert plan.backup is not None
    assert plan.backup.legs[0].trip.trip_id == "1965693"
    assert plan.backup.departure_seconds == parse_gtfs_time("15:12:00")
    assert plan.backup_minutes_late == 5


def test_walk_minutes_shift_leave_by_earlier(feed: Feed) -> None:
    plan = plan_leave_by(
        feed,
        "DBRK",
        "RICH",
        WEEKDAY,
        parse_gtfs_time("15:20:00"),
        walk_min=8,
    )
    assert plan.leave_by_seconds == parse_gtfs_time("14:55:00")
    assert plan.recommended.departure_seconds == parse_gtfs_time("15:03:00")


def test_destination_walk_can_require_an_earlier_train(feed: Feed) -> None:
    plan = plan_leave_by(
        feed,
        "DBRK",
        "RICH",
        WEEKDAY,
        parse_gtfs_time("15:20:00"),
        dest_walk_min=5,
    )
    assert plan.recommended.legs[0].trip.trip_id == "1965692"
    assert plan.recommended.arrival_seconds == parse_gtfs_time("15:05:00")
    assert plan.recommended_arrival_seconds == parse_gtfs_time("15:10:00")
    assert plan.backup is not None
    assert plan.backup.departure_seconds > plan.recommended.departure_seconds
    assert plan.backup_minutes_late is not None
    assert plan.backup_minutes_late > 0


def test_no_backup_when_feed_has_no_later_train(feed: Feed) -> None:
    plan = plan_leave_by(
        feed,
        "RICH",
        "EMBR",
        WEEKDAY,
        parse_gtfs_time("15:30:00"),
    )
    assert plan.recommended.legs[0].trip.trip_id == "1965653"
    assert plan.backup is None
    assert plan.backup_minutes_late is None


def test_transfer_backup_after_missing_the_direct_train(feed: Feed) -> None:
    plan = plan_leave_by(
        feed,
        "DBRK",
        "EMBR",
        WEEKDAY,
        parse_gtfs_time("15:10:00"),
    )
    assert plan.recommended.transfer_count == 0
    assert plan.backup is not None
    assert plan.backup.transfer_count == 1
    assert plan.backup_minutes_late == 17


def test_weekend_has_no_itinerary(feed: Feed) -> None:
    with pytest.raises(NoItineraryError, match="No itinerary"):
        plan_leave_by(
            feed,
            "DBRK",
            "RICH",
            SATURDAY,
            parse_gtfs_time("15:20:00"),
        )


def test_same_origin_and_destination_raises(feed: Feed) -> None:
    with pytest.raises(NoItineraryError, match="same station"):
        plan_leave_by(
            feed,
            "DBRK",
            "berkeley",
            WEEKDAY,
            parse_gtfs_time("15:20:00"),
        )
