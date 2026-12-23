"""Load a GTFS directory or zip using only the Python standard library."""

from __future__ import annotations

import csv
import zipfile
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

from leaveby.models import (
    Calendar,
    CalendarDate,
    Feed,
    Route,
    Stop,
    StopTime,
    Trip,
)

REQUIRED_FILES = (
    "stops.txt",
    "routes.txt",
    "trips.txt",
    "stop_times.txt",
    "calendar.txt",
)
OPTIONAL_FILES = ("calendar_dates.txt",)


class GtfsError(Exception):
    """Base error for GTFS loading and lookup problems."""


class GtfsLoadError(GtfsError):
    """Raised when a feed cannot be read or is missing required files."""


class StopLookupError(GtfsError):
    """Raised when a stop query cannot be resolved to one stop."""


class StopNotFoundError(StopLookupError):
    """Raised when no stop matches the query."""


class AmbiguousStopError(StopLookupError):
    """Raised when a query matches more than one station."""

    def __init__(self, query: str, matches: list[Stop]) -> None:
        self.query = query
        self.matches = matches
        labels = ", ".join(
            f"{stop.stop_name} ({stop.stop_id})" for stop in matches
        )
        super().__init__(f"Ambiguous stop {query!r}: {labels}")


def parse_gtfs_time(value: str) -> int:
    """Parse a GTFS HH:MM:SS time into seconds since service-day start.

    GTFS allows hours greater than 23 for trips that continue after midnight,
    so 25:10:00 is 25 hours after the start of the service day.
    """
    text = value.strip()
    parts = text.split(":")
    if len(parts) != 3:
        raise GtfsLoadError(f"Invalid GTFS time {value!r}")
    try:
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds = int(parts[2])
    except ValueError as exc:
        raise GtfsLoadError(f"Invalid GTFS time {value!r}") from exc
    if hours < 0 or minutes < 0 or seconds < 0 or minutes > 59 or seconds > 59:
        raise GtfsLoadError(f"Invalid GTFS time {value!r}")
    return hours * 3600 + minutes * 60 + seconds


def format_gtfs_time(total_seconds: int) -> str:
    """Format seconds since service-day start as HH:MM:SS."""
    if total_seconds < 0:
        raise ValueError("GTFS times cannot be negative")
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def load_feed(path: str | Path) -> Feed:
    """Load a GTFS feed from a directory path or a .zip file."""
    source_path = Path(path)
    if not source_path.exists():
        raise GtfsLoadError(f"GTFS path not found: {source_path}")

    if source_path.is_dir():
        tables = _read_directory(source_path)
    elif zipfile.is_zipfile(source_path):
        tables = _read_zip(source_path)
    else:
        raise GtfsLoadError(
            f"Expected a GTFS directory or zip file: {source_path}"
        )

    stops = _parse_stops(tables["stops.txt"])
    routes = _parse_routes(tables["routes.txt"])
    trips = _parse_trips(tables["trips.txt"])
    stop_times = _parse_stop_times(tables["stop_times.txt"])
    calendars = _parse_calendars(tables["calendar.txt"])
    calendar_dates = _parse_calendar_dates(tables.get("calendar_dates.txt", []))
    return Feed(
        stops=stops,
        routes=routes,
        trips=trips,
        stop_times=stop_times,
        calendars=calendars,
        calendar_dates=calendar_dates,
    )


def lookup_stop(feed: Feed, query: str) -> Stop:
    """Resolve a station abbreviation, stop id, or partial station name."""
    text = query.strip()
    if not text:
        raise StopNotFoundError("Stop query is empty")

    exact = feed.get_stop(text)
    if exact is not None:
        return exact

    matches = find_stops(feed, text)
    if not matches:
        raise StopNotFoundError(f"No stop matching {query!r}")
    if len(matches) > 1:
        raise AmbiguousStopError(query, matches)
    return matches[0]


def find_stops(feed: Feed, query: str) -> list[Stop]:
    """Return station-level matches for a query, preferring parent stations."""
    text = query.strip()
    if not text:
        return []

    exact = feed.get_stop(text)
    if exact is not None:
        return [exact]

    lowered = text.lower()
    abbreviation_hits = [
        stop
        for stop in feed.stops.values()
        if stop.zone_id is not None and stop.zone_id.lower() == lowered
    ]
    if abbreviation_hits:
        return _unique_stations(feed, abbreviation_hits)

    stations = _station_candidates(feed)
    normalized_query = _normalize_name(text)
    exact_names = [
        stop
        for stop in stations
        if _normalize_name(stop.stop_name) == normalized_query
    ]
    if exact_names:
        return exact_names

    compact_query = _compact_name(text)
    compact_names = [
        stop for stop in stations if _compact_name(stop.stop_name) == compact_query
    ]
    if compact_names:
        return compact_names

    partial = [
        stop
        for stop in stations
        if _normalize_name(text) in _normalize_name(stop.stop_name)
        or compact_query in _compact_name(stop.stop_name)
    ]
    return partial


def _station_candidates(feed: Feed) -> list[Stop]:
    stations = feed.stations()
    if stations:
        return stations
    # Feeds without parent stations still need name lookup.
    return sorted(feed.stops.values(), key=lambda stop: stop.stop_id)


def _unique_stations(feed: Feed, stops: Iterable[Stop]) -> list[Stop]:
    unique: dict[str, Stop] = {}
    for stop in stops:
        station = feed.station_for(stop)
        unique[station.stop_id] = station
    return sorted(unique.values(), key=lambda stop: stop.stop_id)


def _normalize_name(value: str) -> str:
    return " ".join(value.lower().split())


def _compact_name(value: str) -> str:
    return "".join(char for char in value.lower() if char.isalnum())


def _read_directory(directory: Path) -> dict[str, list[dict[str, str]]]:
    tables: dict[str, list[dict[str, str]]] = {}
    for filename in REQUIRED_FILES:
        file_path = directory / filename
        if not file_path.is_file():
            raise GtfsLoadError(f"Missing required GTFS file: {filename}")
        tables[filename] = _read_csv_text(file_path.read_text(encoding="utf-8-sig"))
    for filename in OPTIONAL_FILES:
        file_path = directory / filename
        if file_path.is_file():
            tables[filename] = _read_csv_text(
                file_path.read_text(encoding="utf-8-sig")
            )
    return tables


def _read_zip(zip_path: Path) -> dict[str, list[dict[str, str]]]:
    tables: dict[str, list[dict[str, str]]] = {}
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        for filename in REQUIRED_FILES:
            member = _find_zip_member(names, filename)
            if member is None:
                raise GtfsLoadError(f"Missing required GTFS file: {filename}")
            tables[filename] = _read_csv_text(
                archive.read(member).decode("utf-8-sig")
            )
        for filename in OPTIONAL_FILES:
            member = _find_zip_member(names, filename)
            if member is not None:
                tables[filename] = _read_csv_text(
                    archive.read(member).decode("utf-8-sig")
                )
    return tables


def zip_missing_required_files(zip_path: str | Path) -> list[str]:
    """Return required GTFS filenames that are not present in a zip."""
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
    return [
        filename
        for filename in REQUIRED_FILES
        if _find_zip_member(names, filename) is None
    ]


def _find_zip_member(names: list[str], filename: str) -> str | None:
    matches = [
        name
        for name in names
        if Path(name).name == filename and not name.endswith("/")
    ]
    if not matches:
        return None
    # Prefer a file at the zip root, then the shortest nested path.
    matches.sort(key=lambda name: (name.count("/"), len(name), name))
    return matches[0]


def _read_csv_text(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(text.splitlines())
    if reader.fieldnames is None:
        raise GtfsLoadError("GTFS file is missing a header row")
    rows: list[dict[str, str]] = []
    for raw in reader:
        row = {
            (key or "").strip(): (value or "").strip()
            for key, value in raw.items()
            if key is not None
        }
        if any(row.values()):
            rows.append(row)
    return rows


def _parse_stops(rows: Iterable[dict[str, str]]) -> dict[str, Stop]:
    stops: dict[str, Stop] = {}
    for row in rows:
        stop_id = _require(row, "stop_id")
        if stop_id in stops:
            raise GtfsLoadError(f"Duplicate stop_id {stop_id!r}")
        location_type = _optional_int(row.get("location_type"))
        stops[stop_id] = Stop(
            stop_id=stop_id,
            stop_name=_require(row, "stop_name"),
            stop_lat=_optional_float(row.get("stop_lat")),
            stop_lon=_optional_float(row.get("stop_lon")),
            location_type=0 if location_type is None else location_type,
            parent_station=_optional_text(row.get("parent_station")),
            zone_id=_optional_text(row.get("zone_id")),
            stop_code=_optional_text(row.get("stop_code")),
            platform_code=_optional_text(row.get("platform_code")),
        )
    return stops


def _parse_routes(rows: Iterable[dict[str, str]]) -> dict[str, Route]:
    routes: dict[str, Route] = {}
    for row in rows:
        route_id = _require(row, "route_id")
        if route_id in routes:
            raise GtfsLoadError(f"Duplicate route_id {route_id!r}")
        routes[route_id] = Route(
            route_id=route_id,
            route_type=_require_int(row, "route_type"),
            route_short_name=_optional_text(row.get("route_short_name")),
            route_long_name=_optional_text(row.get("route_long_name")),
            route_color=_optional_text(row.get("route_color")),
            route_text_color=_optional_text(row.get("route_text_color")),
        )
    return routes


def _parse_trips(rows: Iterable[dict[str, str]]) -> dict[str, Trip]:
    trips: dict[str, Trip] = {}
    for row in rows:
        trip_id = _require(row, "trip_id")
        if trip_id in trips:
            raise GtfsLoadError(f"Duplicate trip_id {trip_id!r}")
        trips[trip_id] = Trip(
            trip_id=trip_id,
            route_id=_require(row, "route_id"),
            service_id=_require(row, "service_id"),
            trip_headsign=_optional_text(row.get("trip_headsign")),
            direction_id=_optional_int(row.get("direction_id")),
        )
    return trips


def _parse_stop_times(rows: Iterable[dict[str, str]]) -> list[StopTime]:
    stop_times: list[StopTime] = []
    for row in rows:
        arrival = _optional_text(row.get("arrival_time"))
        departure = _optional_text(row.get("departure_time"))
        if arrival is None and departure is None:
            raise GtfsLoadError(
                f"Stop time for trip {row.get('trip_id')!r} is missing times"
            )
        arrival_text = arrival or departure
        departure_text = departure or arrival
        assert arrival_text is not None
        assert departure_text is not None
        stop_times.append(
            StopTime(
                trip_id=_require(row, "trip_id"),
                stop_id=_require(row, "stop_id"),
                stop_sequence=_require_int(row, "stop_sequence"),
                arrival_seconds=parse_gtfs_time(arrival_text),
                departure_seconds=parse_gtfs_time(departure_text),
                stop_headsign=_optional_text(row.get("stop_headsign")),
                pickup_type=_optional_int(row.get("pickup_type")),
                drop_off_type=_optional_int(row.get("drop_off_type")),
            )
        )
    return stop_times


def _parse_calendars(rows: Iterable[dict[str, str]]) -> dict[str, Calendar]:
    calendars: dict[str, Calendar] = {}
    for row in rows:
        service_id = _require(row, "service_id")
        if service_id in calendars:
            raise GtfsLoadError(f"Duplicate service_id {service_id!r}")
        calendars[service_id] = Calendar(
            service_id=service_id,
            monday=_parse_flag(row, "monday"),
            tuesday=_parse_flag(row, "tuesday"),
            wednesday=_parse_flag(row, "wednesday"),
            thursday=_parse_flag(row, "thursday"),
            friday=_parse_flag(row, "friday"),
            saturday=_parse_flag(row, "saturday"),
            sunday=_parse_flag(row, "sunday"),
            start_date=_parse_date(_require(row, "start_date")),
            end_date=_parse_date(_require(row, "end_date")),
        )
    return calendars


def _parse_calendar_dates(rows: Iterable[dict[str, str]]) -> list[CalendarDate]:
    exceptions: list[CalendarDate] = []
    for row in rows:
        exceptions.append(
            CalendarDate(
                service_id=_require(row, "service_id"),
                date=_parse_date(_require(row, "date")),
                exception_type=_require_int(row, "exception_type"),
            )
        )
    return exceptions


def _parse_date(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except ValueError as exc:
        raise GtfsLoadError(f"Invalid GTFS date {value!r}") from exc


def _parse_flag(row: dict[str, str], field: str) -> bool:
    value = _require(row, field)
    if value not in {"0", "1"}:
        raise GtfsLoadError(f"Invalid {field} flag {value!r}")
    return value == "1"


def _require(row: dict[str, str], field: str) -> str:
    value = _optional_text(row.get(field))
    if value is None:
        raise GtfsLoadError(f"Missing required field {field}")
    return value


def _require_int(row: dict[str, str], field: str) -> int:
    value = _require(row, field)
    try:
        return int(value)
    except ValueError as exc:
        raise GtfsLoadError(f"Invalid integer for {field}: {value!r}") from exc


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def _optional_int(value: str | None) -> int | None:
    text = _optional_text(value)
    if text is None:
        return None
    try:
        return int(text)
    except ValueError as exc:
        raise GtfsLoadError(f"Invalid integer {value!r}") from exc


def _optional_float(value: str | None) -> float | None:
    text = _optional_text(value)
    if text is None:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise GtfsLoadError(f"Invalid number {value!r}") from exc

