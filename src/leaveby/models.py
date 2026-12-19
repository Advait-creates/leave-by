"""Typed records for a parsed GTFS feed."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Stop:
    """A GTFS stop, platform, or parent station."""

    stop_id: str
    stop_name: str
    stop_lat: float | None = None
    stop_lon: float | None = None
    location_type: int = 0
    parent_station: str | None = None
    zone_id: str | None = None
    stop_code: str | None = None
    platform_code: str | None = None

    @property
    def is_station(self) -> bool:
        """True when this row is a parent station (location_type 1)."""
        return self.location_type == 1

    @property
    def is_platform(self) -> bool:
        """True when this row is a stop or platform (location_type 0)."""
        return self.location_type == 0


@dataclass(frozen=True)
class Route:
    """A GTFS route."""

    route_id: str
    route_type: int
    route_short_name: str | None = None
    route_long_name: str | None = None
    route_color: str | None = None
    route_text_color: str | None = None


@dataclass(frozen=True)
class Trip:
    """A GTFS trip on one route and service."""

    trip_id: str
    route_id: str
    service_id: str
    trip_headsign: str | None = None
    direction_id: int | None = None


@dataclass(frozen=True)
class StopTime:
    """One stop on a trip, with times as seconds since service-day start."""

    trip_id: str
    stop_id: str
    stop_sequence: int
    arrival_seconds: int
    departure_seconds: int
    stop_headsign: str | None = None
    pickup_type: int | None = None
    drop_off_type: int | None = None


@dataclass(frozen=True)
class Calendar:
    """Weekly service pattern from calendar.txt."""

    service_id: str
    monday: bool
    tuesday: bool
    wednesday: bool
    thursday: bool
    friday: bool
    saturday: bool
    sunday: bool
    start_date: date
    end_date: date

    def runs_on_weekday(self, weekday: int) -> bool:
        """Return whether this service runs on a weekday (Monday is 0)."""
        flags = (
            self.monday,
            self.tuesday,
            self.wednesday,
            self.thursday,
            self.friday,
            self.saturday,
            self.sunday,
        )
        return flags[weekday]


@dataclass(frozen=True)
class CalendarDate:
    """A calendar_dates.txt exception: 1 adds service, 2 removes it."""

    service_id: str
    date: date
    exception_type: int


@dataclass
class Feed:
    """A parsed GTFS feed with lookup helpers used by later milestones."""

    stops: dict[str, Stop]
    routes: dict[str, Route]
    trips: dict[str, Trip]
    stop_times: list[StopTime]
    calendars: dict[str, Calendar]
    calendar_dates: list[CalendarDate] = field(default_factory=list)
    stop_times_by_trip: dict[str, list[StopTime]] = field(default_factory=dict)
    _stops_by_lower_id: dict[str, Stop] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self._stops_by_lower_id = {
            stop_id.lower(): stop for stop_id, stop in self.stops.items()
        }
        if not self.stop_times_by_trip:
            grouped: dict[str, list[StopTime]] = {}
            for stop_time in self.stop_times:
                grouped.setdefault(stop_time.trip_id, []).append(stop_time)
            for trip_stop_times in grouped.values():
                trip_stop_times.sort(key=lambda item: item.stop_sequence)
            self.stop_times_by_trip = grouped

    def get_stop(self, stop_id: str) -> Stop | None:
        """Return a stop by id, ignoring case, or None if it is missing."""
        return self._stops_by_lower_id.get(stop_id.lower())

    def stations(self) -> list[Stop]:
        """Return parent stations, sorted by stop id."""
        stations = [stop for stop in self.stops.values() if stop.is_station]
        return sorted(stations, key=lambda stop: stop.stop_id)

    def child_stops(self, station_id: str) -> list[Stop]:
        """Return platform stops whose parent_station matches station_id."""
        parent = self.get_stop(station_id)
        parent_id = parent.stop_id if parent is not None else station_id
        children = [
            stop
            for stop in self.stops.values()
            if stop.parent_station == parent_id
        ]
        return sorted(children, key=lambda stop: stop.stop_id)

    def station_for(self, stop: Stop) -> Stop:
        """Return the parent station for a platform, or the stop itself."""
        if stop.parent_station:
            parent = self.stops.get(stop.parent_station)
            if parent is not None:
                return parent
        return stop

    def service_runs_on(self, service_id: str, day: date) -> bool:
        """Return whether a service id is active on a calendar date."""
        for exception in self.calendar_dates:
            if exception.service_id == service_id and exception.date == day:
                return exception.exception_type == 1

        calendar = self.calendars.get(service_id)
        if calendar is None:
            return False
        if day < calendar.start_date or day > calendar.end_date:
            return False
        return calendar.runs_on_weekday(day.weekday())
