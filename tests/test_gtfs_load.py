"""Tests for loading the vendored BART fixture from a directory or zip."""

import shutil
import zipfile
from datetime import date
from pathlib import Path

import pytest

from gtfs_helpers import write_feed
from leaveby.gtfs import GtfsLoadError, load_feed

SERVICE_ID = "2026_08_10-DX-MVS-Weekday-015"


@pytest.fixture(params=["directory", "zip"])
def feed_path(
    request: pytest.FixtureRequest, fixture_dir: Path, fixture_zip: Path
) -> Path:
    if request.param == "directory":
        return fixture_dir
    return fixture_zip


def test_load_fixture_counts(feed_path: Path) -> None:
    feed = load_feed(feed_path)
    assert len(feed.stops) == 12
    assert len(feed.routes) == 4
    assert len(feed.trips) == 6
    assert len(feed.stop_times) == 22
    assert len(feed.calendars) == 1
    assert len(feed.calendar_dates) == 5


def test_load_fixture_parent_stations_and_platforms(feed_path: Path) -> None:
    feed = load_feed(feed_path)
    stations = {stop.stop_id: stop for stop in feed.stations()}
    assert set(stations) == {"DBRK", "MCAR", "EMBR", "RICH"}

    downtown = feed.stops["DBRK"]
    assert downtown.is_station
    assert downtown.stop_name == "Downtown Berkeley"
    assert downtown.parent_station is None
    assert downtown.zone_id == "DBRK"

    platforms = feed.child_stops("DBRK")
    assert [stop.stop_id for stop in platforms] == ["R20-1", "R20-2"]
    for platform in platforms:
        assert platform.is_platform
        assert platform.parent_station == "DBRK"
        assert feed.station_for(platform).stop_id == "DBRK"


def test_load_fixture_routes_trips_and_stop_times(feed_path: Path) -> None:
    feed = load_feed(feed_path)
    orange_north = feed.routes["3"]
    assert orange_north.route_short_name == "Orange-N"
    assert orange_north.route_type == 1

    trip = feed.trips["1965394"]
    assert trip.route_id == "3"
    assert trip.service_id == SERVICE_ID
    assert trip.trip_headsign == "OAK Airport / Richmond"

    stop_times = feed.stop_times_by_trip["1965394"]
    assert [item.stop_id for item in stop_times] == ["K30-1", "R20-1", "R60-1"]
    assert [item.stop_sequence for item in stop_times] == [15, 17, 21]
    assert stop_times[1].arrival_seconds == 15 * 3600 + 3 * 60
    assert stop_times[1].departure_seconds == 15 * 3600 + 3 * 60


def test_load_fixture_calendar_and_holiday_removals(feed_path: Path) -> None:
    feed = load_feed(feed_path)
    calendar = feed.calendars[SERVICE_ID]
    assert calendar.monday and calendar.friday
    assert not calendar.saturday and not calendar.sunday
    assert calendar.start_date == date(2026, 8, 10)
    assert calendar.end_date == date(2027, 1, 8)

    assert feed.service_runs_on(SERVICE_ID, date(2026, 12, 21))
    assert not feed.service_runs_on(SERVICE_ID, date(2026, 12, 19))
    assert not feed.service_runs_on(SERVICE_ID, date(2026, 12, 25))
    assert not feed.service_runs_on(SERVICE_ID, date(2026, 8, 9))


def test_directory_and_zip_loads_match(fixture_dir: Path, fixture_zip: Path) -> None:
    directory_feed = load_feed(fixture_dir)
    zip_feed = load_feed(fixture_zip)
    assert directory_feed.stops == zip_feed.stops
    assert directory_feed.routes == zip_feed.routes
    assert directory_feed.trips == zip_feed.trips
    assert directory_feed.stop_times == zip_feed.stop_times
    assert directory_feed.calendars == zip_feed.calendars
    assert directory_feed.calendar_dates == zip_feed.calendar_dates


def test_zip_with_nested_folder(tmp_path: Path, fixture_dir: Path) -> None:
    zip_path = tmp_path / "nested.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for path in fixture_dir.iterdir():
            if path.is_file():
                archive.write(path, arcname=f"google_transit/{path.name}")
    feed = load_feed(zip_path)
    assert "DBRK" in feed.stops


def test_missing_path_raises() -> None:
    with pytest.raises(GtfsLoadError, match="not found"):
        load_feed("/tmp/leave-by-missing-gtfs-feed")


def test_missing_required_file_raises(tmp_path: Path, fixture_dir: Path) -> None:
    broken = tmp_path / "broken"
    shutil.copytree(fixture_dir, broken)
    (broken / "trips.txt").unlink()
    with pytest.raises(GtfsLoadError, match="trips.txt"):
        load_feed(broken)


def test_calendar_dates_are_optional(tmp_path: Path, fixture_dir: Path) -> None:
    copy_dir = tmp_path / "no-dates"
    shutil.copytree(fixture_dir, copy_dir)
    (copy_dir / "calendar_dates.txt").unlink()
    feed = load_feed(copy_dir)
    assert feed.calendar_dates == []
    assert feed.service_runs_on(SERVICE_ID, date(2026, 12, 25))


def test_post_midnight_stop_times(tmp_path: Path) -> None:
    write_feed(
        tmp_path / "late",
        stops="S1,,Late Stop,,37.8,-122.2,LATE,,0,,\n",
        stop_times="T1,25:10:00,25:11:30,S1,1,,,,\n",
    )
    feed = load_feed(tmp_path / "late")
    stop_time = feed.stop_times[0]
    assert stop_time.arrival_seconds == 25 * 3600 + 10 * 60
    assert stop_time.departure_seconds == 25 * 3600 + 11 * 60 + 30


def test_non_zip_file_raises(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("not a feed", encoding="utf-8")
    with pytest.raises(GtfsLoadError, match="directory or zip"):
        load_feed(path)
