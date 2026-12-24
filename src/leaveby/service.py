"""Shared arrive-by and calendar queries used by the CLI and serve."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time

from leaveby.feed import resolve_feed_path
from leaveby.geo import nearest_station, walk_minutes_for_distance
from leaveby.gtfs import (
    GtfsError,
    GtfsLoadError,
    load_feed,
    lookup_stop,
    parse_gtfs_time,
)
from leaveby.ics import (
    LOCAL_TZ,
    CalendarEvent,
    IcsError,
    combine_day_and_clock,
    event_clock_seconds,
    load_calendar,
    remaining_events,
)
from leaveby.models import Feed, Stop
from leaveby.planner import LeaveByPlan, NoItineraryError, plan_leave_by


class QueryError(Exception):
    """Raised when a leave-by query cannot be completed."""

    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True)
class ArriveByResult:
    """A planned trip plus the feed and query text used to build it."""

    plan: LeaveByPlan
    feed: Feed
    day: date
    origin_query: str
    destination_query: str
    origin_distance_m: float | None


@dataclass(frozen=True)
class CalendarResult:
    """Remaining classes and a leave-by plan for each one."""

    day: date
    origin: Stop
    destination: Stop
    items: list[tuple[CalendarEvent, LeaveByPlan | None, str | None]]
    feed: Feed
    origin_query: str
    destination_query: str
    origin_distance_m: float | None
    walk_min: int
    dest_walk_min: int


def execute_arrive_by(
    *,
    origin: str | None,
    destination: str | None,
    arrive_by: str | None,
    day: str | None,
    feed: str | None,
    walk_min: int | None,
    dest_walk_min: int,
    origin_lat: float | None,
    origin_lon: float | None,
) -> ArriveByResult:
    """Plan the latest on-time trip for an origin, destination, and time."""
    origin_text, destination_text, coord = resolve_places(
        origin, destination, origin_lat, origin_lon
    )
    if arrive_by is None:
        raise QueryError("Missing --arrive-by.")
    arrive_by_seconds = parse_arrive_by(arrive_by)
    service_day = parse_day(day)
    _check_walk_minutes(walk_min, dest_walk_min)

    loaded, origin_query, resolved_walk, origin_distance_m = (
        load_and_resolve_origin(feed, origin_text, coord, walk_min)
    )

    try:
        plan = plan_leave_by(
            loaded,
            origin_query,
            destination_text,
            service_day,
            arrive_by_seconds,
            walk_min=resolved_walk,
            dest_walk_min=dest_walk_min,
        )
    except NoItineraryError as exc:
        raise QueryError(str(exc), code=1) from exc
    except GtfsError as exc:
        raise QueryError(str(exc)) from exc

    return ArriveByResult(
        plan=plan,
        feed=loaded,
        day=service_day,
        origin_query=origin_text,
        destination_query=destination_text,
        origin_distance_m=origin_distance_m,
    )


def execute_calendar(
    *,
    origin: str | None,
    destination: str | None,
    arrive_by: str | None,
    day: str | None,
    feed: str | None,
    walk_min: int | None,
    dest_walk_min: int,
    origin_lat: float | None,
    origin_lon: float | None,
    calendar: str,
    from_station: str | None,
    to_station: str | None,
    now: str | None,
) -> CalendarResult:
    """Plan leave-by times for remaining classes on one day."""
    if arrive_by is not None:
        raise QueryError("Use --arrive-by or --calendar, not both.")
    if from_station is not None and origin is not None:
        raise QueryError("Pass the origin as --from or as a station, not both.")
    if to_station is not None and destination is not None:
        raise QueryError(
            "Pass the destination as --to or as a station, not both."
        )

    origin_arg = from_station if from_station is not None else origin
    destination_arg = to_station if to_station is not None else destination
    origin_text, destination_text, coord = resolve_places(
        origin_arg, destination_arg, origin_lat, origin_lon
    )
    _check_walk_minutes(walk_min, dest_walk_min)

    service_day = parse_calendar_day(day)
    cutoff = calendar_cutoff(service_day, now)

    try:
        events = load_calendar(calendar)
    except IcsError as exc:
        raise QueryError(str(exc)) from exc

    remaining = remaining_events(events, service_day, cutoff)
    loaded, origin_query, resolved_walk, origin_distance_m = (
        load_and_resolve_origin(feed, origin_text, coord, walk_min)
    )

    try:
        origin_stop = loaded.station_for(lookup_stop(loaded, origin_query))
        destination_stop = loaded.station_for(
            lookup_stop(loaded, destination_text)
        )
    except GtfsError as exc:
        raise QueryError(str(exc)) from exc

    items: list[tuple[CalendarEvent, LeaveByPlan | None, str | None]] = []
    for event in remaining:
        arrive_by_seconds = event_clock_seconds(event)
        try:
            plan = plan_leave_by(
                loaded,
                origin_query,
                destination_text,
                service_day,
                arrive_by_seconds,
                walk_min=resolved_walk,
                dest_walk_min=dest_walk_min,
            )
        except NoItineraryError as exc:
            items.append((event, None, str(exc)))
            continue
        except GtfsError as exc:
            raise QueryError(str(exc)) from exc
        items.append((event, plan, None))

    return CalendarResult(
        day=service_day,
        origin=origin_stop,
        destination=destination_stop,
        items=items,
        feed=loaded,
        origin_query=origin_text,
        destination_query=destination_text,
        origin_distance_m=origin_distance_m,
        walk_min=resolved_walk,
        dest_walk_min=dest_walk_min,
    )


def load_and_resolve_origin(
    feed: str | None,
    origin_text: str,
    coord: tuple[float, float] | None,
    walk_min: int | None,
) -> tuple[Feed, str, int, float | None]:
    """Load the feed and, for coordinates, pick the nearest station."""
    feed_path = resolve_feed_path(feed)
    try:
        loaded = load_feed(feed_path)
    except GtfsLoadError as exc:
        raise QueryError(str(exc)) from exc

    origin_distance_m: float | None = None
    origin_query = origin_text
    resolved_walk = 0 if walk_min is None else walk_min

    if coord is not None:
        lat, lon = coord
        try:
            station, origin_distance_m = nearest_station(loaded, lat, lon)
        except ValueError as exc:
            raise QueryError(str(exc)) from exc
        origin_query = station.stop_id
        if walk_min is None:
            resolved_walk = walk_minutes_for_distance(origin_distance_m)

    return loaded, origin_query, resolved_walk, origin_distance_m


def resolve_places(
    origin: str | None,
    destination: str | None,
    origin_lat: float | None,
    origin_lon: float | None,
) -> tuple[str, str, tuple[float, float] | None]:
    """Return origin text, destination text, and optional coordinates."""
    flags_given = origin_lat is not None or origin_lon is not None
    if flags_given and (origin_lat is None or origin_lon is None):
        raise QueryError("Pass both --origin-lat and --origin-lon.")
    if flags_given:
        _validate_coord(origin_lat, origin_lon)

    origin_coord = parse_lat_lon(origin) if origin is not None else None
    if origin_coord is not None and flags_given:
        raise QueryError(
            "Pass origin coordinates either as lat,lon or with "
            "--origin-lat/--origin-lon, not both."
        )

    if flags_given:
        assert origin_lat is not None and origin_lon is not None
        coord = (origin_lat, origin_lon)
        if destination is None and origin is not None:
            # leave-by --origin-lat ... --origin-lon ... RICH
            destination = origin
            origin = None
        if destination is None:
            raise QueryError("Missing destination station.")
        if origin is not None:
            raise QueryError(
                "Do not pass an origin station together with "
                "--origin-lat/--origin-lon."
            )
        return f"{origin_lat},{origin_lon}", destination, coord

    if origin_coord is not None:
        if destination is None:
            raise QueryError("Missing destination station.")
        lat, lon = origin_coord
        _validate_coord(lat, lon)
        return origin or "", destination, origin_coord

    if origin is None or destination is None:
        raise QueryError("Pass an origin and a destination station.")
    return origin, destination, None


def parse_lat_lon(text: str) -> tuple[float, float] | None:
    if "," not in text:
        return None
    left, right = text.split(",", 1)
    try:
        return float(left.strip()), float(right.strip())
    except ValueError:
        return None


def parse_arrive_by(value: str) -> int:
    return parse_clock(value, flag="--arrive-by", allow_next_day=True)


def parse_clock(
    value: str, *, flag: str, allow_next_day: bool = False
) -> int:
    text = value.strip()
    parts = text.split(":")
    if len(parts) == 2:
        text = f"{parts[0]}:{parts[1]}:00"
    try:
        seconds = parse_gtfs_time(text)
    except GtfsLoadError as exc:
        raise QueryError(
            f"Invalid {flag} {value!r}. Use HH:MM or HH:MM:SS."
        ) from exc
    if not allow_next_day and seconds >= 24 * 3600:
        raise QueryError(f"Invalid {flag} {value!r}. Use HH:MM or HH:MM:SS.")
    return seconds


def parse_day(value: str | None) -> date:
    if value is None:
        return date.today()
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise QueryError(
            f"Invalid --date {value!r}. Use YYYY-MM-DD."
        ) from exc


def parse_calendar_day(value: str | None) -> date:
    if value is None:
        return datetime.now(LOCAL_TZ).date()
    return parse_day(value)


def calendar_cutoff(day: date, now: str | None) -> datetime:
    if now is None:
        return datetime.now(LOCAL_TZ)
    seconds = parse_clock(now, flag="--now")
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return combine_day_and_clock(day, time(hours, minutes, secs))


def _validate_coord(lat: float | None, lon: float | None) -> None:
    if lat is None or lon is None:
        raise QueryError("Pass both latitude and longitude.")
    if lat < -90 or lat > 90:
        raise QueryError(f"Latitude {lat} is out of range.")
    if lon < -180 or lon > 180:
        raise QueryError(f"Longitude {lon} is out of range.")


def _check_walk_minutes(walk_min: int | None, dest_walk_min: int) -> None:
    if dest_walk_min < 0:
        raise QueryError("--dest-walk-min cannot be negative.")
    if walk_min is not None and walk_min < 0:
        raise QueryError("--walk-min cannot be negative.")
