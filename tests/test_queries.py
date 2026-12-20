"""Timetable query tests against the vendored BART fixture."""

from datetime import date
from pathlib import Path

import pytest

from gtfs_helpers import write_feed
from leaveby.gtfs import load_feed, parse_gtfs_time
from leaveby.models import Feed
from leaveby.queries import (
    active_service_ids,
    departures_from,
    itineraries_arriving_by,
)

SERVICE_ID = "2026_08_10-DX-MVS-Weekday-015"
WEEKDAY = date(2026, 12, 21)
SATURDAY = date(2026, 12, 19)
CHRISTMAS = date(2026, 12, 25)


@pytest.fixture
def feed(fixture_dir: Path) -> Feed:
    return load_feed(fixture_dir)


def test_weekday_service_is_active(feed: Feed) -> None:
    assert active_service_ids(feed, WEEKDAY) == {SERVICE_ID}


def test_weekend_and_holiday_have_no_active_service(feed: Feed) -> None:
    assert active_service_ids(feed, SATURDAY) == set()
    assert active_service_ids(feed, CHRISTMAS) == set()


def test_known_fixture_trip_is_listed_as_a_departure(feed: Feed) -> None:
    departures = departures_from(
        feed, "DBRK", WEEKDAY, parse_gtfs_time("15:00:00")
    )
    trip_ids = [item.trip.trip_id for item in departures]
    assert "1965394" in trip_ids

    known = next(item for item in departures if item.trip.trip_id == "1965394")
    assert known.route.route_id == "3"
    assert known.station.stop_id == "DBRK"
    assert known.stop.stop_id == "R20-1"
    assert known.departure_seconds == parse_gtfs_time("15:03:00")
    assert known.headsign == "Richmond"
    assert known.direction_id == 0


def test_known_fixture_trip_is_found_as_an_itinerary(feed: Feed) -> None:
    itineraries = itineraries_arriving_by(
        feed,
        "EMBR",
        "RICH",
        WEEKDAY,
        parse_gtfs_time("15:10:00"),
    )
    trip_ids = [
        itinerary.legs[0].trip.trip_id
        for itinerary in itineraries
        if itinerary.transfer_count == 0
    ]
    assert "1965692" in trip_ids

    known = next(
        itinerary
        for itinerary in itineraries
        if itinerary.legs[0].trip.trip_id == "1965692"
        and itinerary.transfer_count == 0
    )
    leg = known.legs[0]
    assert known.arrival_seconds == parse_gtfs_time("15:05:00")
    assert leg.departure_seconds == parse_gtfs_time("14:29:00")
    assert leg.board_stop.stop_id == "M16-2"
    assert leg.alight_stop.stop_id == "R60-1"
    assert [stop.stop_id for stop in leg.stops] == [
        "M16-2",
        "K30-1",
        "R20-1",
        "R60-1",
    ]
    assert leg.route.route_short_name == "Red-N"
    assert leg.headsign == "Richmond"


def test_too_late_arrive_by_returns_no_itinerary(feed: Feed) -> None:
    itineraries = itineraries_arriving_by(
        feed,
        "EMBR",
        "RICH",
        WEEKDAY,
        parse_gtfs_time("15:00:00"),
    )
    assert itineraries == []


def test_too_early_arrive_by_returns_no_itinerary(feed: Feed) -> None:
    itineraries = itineraries_arriving_by(
        feed,
        "DBRK",
        "RICH",
        WEEKDAY,
        parse_gtfs_time("14:00:00"),
    )
    assert itineraries == []


def test_weekend_has_no_departures(feed: Feed) -> None:
    departures = departures_from(
        feed, "DBRK", SATURDAY, parse_gtfs_time("00:00:00")
    )
    assert departures == []
    itineraries = itineraries_arriving_by(
        feed,
        "DBRK",
        "RICH",
        SATURDAY,
        parse_gtfs_time("16:00:00"),
    )
    assert itineraries == []


def test_calendar_dates_exception_has_no_departures(feed: Feed) -> None:
    departures = departures_from(
        feed, "MCAR", CHRISTMAS, parse_gtfs_time("00:00:00")
    )
    assert departures == []
    itineraries = itineraries_arriving_by(
        feed,
        "MCAR",
        "DBRK",
        CHRISTMAS,
        parse_gtfs_time("16:00:00"),
    )
    assert itineraries == []


def test_departures_are_sorted_and_respect_after_time(feed: Feed) -> None:
    after = parse_gtfs_time("14:52:00")
    departures = departures_from(feed, "berkeley", WEEKDAY, after)
    times = [item.departure_seconds for item in departures]
    assert times == sorted(times)
    assert times
    assert all(departure_seconds > after for departure_seconds in times)
    assert parse_gtfs_time("14:52:00") not in times
    assert parse_gtfs_time("14:57:00") in times
    assert parse_gtfs_time("15:03:00") in times


def test_station_departures_include_both_platforms(feed: Feed) -> None:
    departures = departures_from(
        feed, "DBRK", WEEKDAY, parse_gtfs_time("14:00:00")
    )
    platform_ids = {item.stop.stop_id for item in departures}
    assert platform_ids == {"R20-1", "R20-2"}


def test_transfer_itinerary_at_a_shared_station(feed: Feed) -> None:
    itineraries = itineraries_arriving_by(
        feed,
        "RICH",
        "EMBR",
        WEEKDAY,
        parse_gtfs_time("15:30:00"),
    )
    transfers = [
        itinerary for itinerary in itineraries if itinerary.transfer_count == 1
    ]
    assert transfers

    match = next(
        itinerary
        for itinerary in transfers
        if itinerary.legs[0].trip.trip_id == "1965451"
        and itinerary.legs[1].trip.trip_id == "1965653"
        and itinerary.legs[0].alight_stop.stop_id == "R20-2"
        and itinerary.legs[1].board_stop.stop_id == "R20-2"
    )
    first, second = match.legs
    assert first.arrival_seconds == parse_gtfs_time("14:57:00")
    assert second.departure_seconds == parse_gtfs_time("15:04:00")
    assert match.arrival_seconds == parse_gtfs_time("15:27:00")
    assert first.alight_stop.parent_station == "DBRK"
    assert second.board_stop.parent_station == "DBRK"


def test_platform_transfer_between_directions(feed: Feed) -> None:
    itineraries = itineraries_arriving_by(
        feed,
        "RICH",
        "DBRK",
        WEEKDAY,
        parse_gtfs_time("15:15:00"),
        min_transfer_seconds=60,
    )
    match = next(
        (
            itinerary
            for itinerary in itineraries
            if itinerary.transfer_count == 1
            and itinerary.legs[0].trip.trip_id == "1965451"
            and itinerary.legs[1].trip.trip_id == "1965693"
            and itinerary.legs[0].alight_stop.stop_id == "K30-2"
            and itinerary.legs[1].board_stop.stop_id == "K30-1"
        ),
        None,
    )
    assert match is not None
    first, second = match.legs
    assert first.arrival_seconds == parse_gtfs_time("15:02:00")
    assert second.departure_seconds == parse_gtfs_time("15:06:00")
    assert match.arrival_seconds == parse_gtfs_time("15:11:00")
    assert first.alight_stop.parent_station == "MCAR"
    assert second.board_stop.parent_station == "MCAR"


def test_post_midnight_departures_stay_on_the_service_day(
    tmp_path: Path,
) -> None:
    write_feed(
        tmp_path / "late",
        stops=(
            "AAA,,Alpha,,37.8,-122.2,AAA,,1,,\n"
            "A1,,Alpha,,37.8,-122.2,AAA,,0,AAA,1\n"
            "BBB,,Beta,,37.9,-122.3,BBB,,1,,\n"
            "B1,,Beta,,37.9,-122.3,BBB,,0,BBB,1\n"
        ),
        trips="1,WKDY,LATE,Beta,0,,,,1,1\n",
        stop_times=(
            "LATE,24:50:00,24:51:00,A1,1,,,,\n"
            "LATE,25:10:00,25:11:00,B1,2,,,,\n"
        ),
        calendar="WKDY,1,1,1,1,1,0,0,20260810,20270108\n",
        calendar_dates="",
    )
    late_feed = load_feed(tmp_path / "late")
    departures = departures_from(
        late_feed, "AAA", WEEKDAY, parse_gtfs_time("24:00:00")
    )
    assert len(departures) == 1
    assert departures[0].trip.trip_id == "LATE"
    assert departures[0].departure_seconds == parse_gtfs_time("24:51:00")

    itineraries = itineraries_arriving_by(
        late_feed,
        "AAA",
        "BBB",
        WEEKDAY,
        parse_gtfs_time("25:10:00"),
    )
    assert len(itineraries) == 1
    assert itineraries[0].arrival_seconds == parse_gtfs_time("25:10:00")
