"""Smoke tests for the vendored BART GTFS fixture."""

import csv
from pathlib import Path

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "gtfs"

EXPECTED_HEADERS = {
    "stops.txt": [
        "stop_id",
        "stop_code",
        "stop_name",
        "stop_desc",
        "stop_lat",
        "stop_lon",
        "zone_id",
        "stop_url",
        "location_type",
        "parent_station",
        "platform_code",
    ],
    "routes.txt": [
        "route_id",
        "route_short_name",
        "route_long_name",
        "route_desc",
        "route_type",
        "route_url",
        "route_color",
        "route_text_color",
    ],
    "trips.txt": [
        "route_id",
        "service_id",
        "trip_id",
        "trip_headsign",
        "direction_id",
        "block_id",
        "shape_id",
        "trip_load_information",
        "wheelchair_accessible",
        "bikes_allowed",
    ],
    "stop_times.txt": [
        "trip_id",
        "arrival_time",
        "departure_time",
        "stop_id",
        "stop_sequence",
        "stop_headsign",
        "pickup_type",
        "drop_off_type",
        "shape_dist_traveled",
    ],
    "calendar.txt": [
        "service_id",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "start_date",
        "end_date",
    ],
    "calendar_dates.txt": [
        "service_id",
        "date",
        "exception_type",
    ],
}


def test_fixture_directory_exists() -> None:
    assert FIXTURE_DIR.is_dir()


def test_fixture_files_are_readable_csv_with_expected_headers() -> None:
    for filename, expected in EXPECTED_HEADERS.items():
        path = FIXTURE_DIR / filename
        assert path.is_file(), f"missing {filename}"
        with path.open(newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader)
            rows = list(reader)
        assert header == expected
        assert rows, f"{filename} has a header but no data rows"
