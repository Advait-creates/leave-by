"""Timetable queries over a parsed GTFS feed."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leaveby.gtfs import lookup_stop
from leaveby.models import Feed, Route, Stop, StopTime, Trip

# Small default so a rider can change platforms at the same station.
DEFAULT_MIN_TRANSFER_SECONDS = 60


@dataclass(frozen=True)
class Departure:
    """One train leaving a station on a service day."""

    trip: Trip
    route: Route
    stop: Stop
    station: Stop
    arrival_seconds: int
    departure_seconds: int
    headsign: str | None
    direction_id: int | None


@dataclass(frozen=True)
class Leg:
    """One ride on a single trip, from a board stop to an alight stop."""

    trip: Trip
    route: Route
    board_stop: Stop
    alight_stop: Stop
    departure_seconds: int
    arrival_seconds: int
    stops: tuple[Stop, ...]
    headsign: str | None
    direction_id: int | None


@dataclass(frozen=True)
class Itinerary:
    """A direct ride, or two rides joined by a transfer at one station."""

    legs: tuple[Leg, ...]

    @property
    def departure_seconds(self) -> int:
        return self.legs[0].departure_seconds

    @property
    def arrival_seconds(self) -> int:
        return self.legs[-1].arrival_seconds

    @property
    def transfer_count(self) -> int:
        return max(0, len(self.legs) - 1)


def active_service_ids(feed: Feed, day: date) -> set[str]:
    """Return service ids that run on a calendar date.

    Weekly calendar.txt rows are applied first. calendar_dates.txt can then
    add a service (exception_type 1) or remove it (exception_type 2).
    """
    service_ids = set(feed.calendars)
    for exception in feed.calendar_dates:
        service_ids.add(exception.service_id)
    return {
        service_id
        for service_id in service_ids
        if feed.service_runs_on(service_id, day)
    }


def departures_from(
    feed: Feed,
    station_query: str,
    day: date,
    after_seconds: int,
) -> list[Departure]:
    """List departures from a station after a service-day time.

    Parent stations include their platform child stops. Times are seconds
    since the start of the service day, so values at or after 24:00:00 stay
    on the same service day. A departure is included when it is strictly
    after `after_seconds`. Results are sorted by departure time.
    """
    station, stop_ids = _station_stop_ids(feed, station_query)
    active = active_service_ids(feed, day)
    departures: list[Departure] = []

    for trip in feed.trips.values():
        if trip.service_id not in active:
            continue
        route = feed.routes.get(trip.route_id)
        if route is None:
            continue
        for stop_time in feed.stop_times_by_trip.get(trip.trip_id, []):
            if stop_time.stop_id not in stop_ids:
                continue
            if stop_time.departure_seconds <= after_seconds:
                continue
            if not _pickup_allowed(stop_time):
                continue
            stop = feed.stops.get(stop_time.stop_id)
            if stop is None:
                continue
            departures.append(
                Departure(
                    trip=trip,
                    route=route,
                    stop=stop,
                    station=station,
                    arrival_seconds=stop_time.arrival_seconds,
                    departure_seconds=stop_time.departure_seconds,
                    headsign=_headsign(trip, stop_time),
                    direction_id=trip.direction_id,
                )
            )

    departures.sort(
        key=lambda item: (
            item.departure_seconds,
            item.trip.trip_id,
            item.stop.stop_id,
        )
    )
    return departures


def itineraries_arriving_by(
    feed: Feed,
    origin_query: str,
    destination_query: str,
    day: date,
    arrive_by_seconds: int,
    *,
    min_transfer_seconds: int = DEFAULT_MIN_TRANSFER_SECONDS,
) -> list[Itinerary]:
    """Find itineraries from origin to destination that arrive by a time.

    Direct trips are included, plus itineraries with one transfer at a
    shared station. A transfer may change platforms at that station, and
    the rider needs at least `min_transfer_seconds` between arrival and
    the next departure. Results are sorted by arrival time, then by
    departure time.
    """
    origin_station, origin_ids = _station_stop_ids(feed, origin_query)
    destination_station, destination_ids = _station_stop_ids(
        feed, destination_query
    )
    if origin_station.stop_id == destination_station.stop_id:
        return []

    active_trips = _active_trips(feed, day)
    itineraries: list[Itinerary] = []
    seen: set[tuple[tuple[str, str, str], ...]] = set()

    for trip in active_trips:
        for leg in _direct_legs(
            feed, trip, origin_ids, destination_ids, arrive_by_seconds
        ):
            itinerary = Itinerary(legs=(leg,))
            _add_itinerary(itineraries, seen, itinerary)

    for first_trip in active_trips:
        first_rides = _rides_from_origin(
            feed, first_trip, origin_ids, origin_station.stop_id
        )
        if not first_rides:
            continue
        for second_trip in active_trips:
            if second_trip.trip_id == first_trip.trip_id:
                continue
            second_rides = _rides_to_destination(
                feed,
                second_trip,
                destination_ids,
                destination_station.stop_id,
                arrive_by_seconds,
            )
            if not second_rides:
                continue
            for first_leg, transfer_station_id in first_rides:
                for second_leg, board_station_id in second_rides:
                    if transfer_station_id != board_station_id:
                        continue
                    ready_at = (
                        first_leg.arrival_seconds + min_transfer_seconds
                    )
                    if second_leg.departure_seconds < ready_at:
                        continue
                    itinerary = Itinerary(legs=(first_leg, second_leg))
                    _add_itinerary(itineraries, seen, itinerary)

    itineraries.sort(
        key=lambda item: (
            item.arrival_seconds,
            item.departure_seconds,
            tuple(leg.trip.trip_id for leg in item.legs),
        )
    )
    return itineraries


def _station_stop_ids(feed: Feed, query: str) -> tuple[Stop, set[str]]:
    """Resolve a query to a station and the stop ids that belong to it."""
    stop = lookup_stop(feed, query)
    station = feed.station_for(stop)
    stop_ids = {station.stop_id, stop.stop_id}
    for child in feed.child_stops(station.stop_id):
        stop_ids.add(child.stop_id)
    return station, stop_ids


def _active_trips(feed: Feed, day: date) -> list[Trip]:
    active = active_service_ids(feed, day)
    trips = [
        trip for trip in feed.trips.values() if trip.service_id in active
    ]
    trips.sort(key=lambda trip: trip.trip_id)
    return trips


def _direct_legs(
    feed: Feed,
    trip: Trip,
    origin_ids: set[str],
    destination_ids: set[str],
    arrive_by_seconds: int,
) -> list[Leg]:
    legs: list[Leg] = []
    stop_times = feed.stop_times_by_trip.get(trip.trip_id, [])
    for board in stop_times:
        if board.stop_id not in origin_ids or not _pickup_allowed(board):
            continue
        for alight in stop_times:
            if alight.stop_id not in destination_ids:
                continue
            if alight.stop_sequence <= board.stop_sequence:
                continue
            if not _dropoff_allowed(alight):
                continue
            if alight.arrival_seconds > arrive_by_seconds:
                continue
            leg = _make_leg(feed, trip, board, alight)
            if leg is not None:
                legs.append(leg)
    return legs


def _rides_from_origin(
    feed: Feed,
    trip: Trip,
    origin_ids: set[str],
    origin_station_id: str,
) -> list[tuple[Leg, str]]:
    """Return rides that leave the origin and alight at another station."""
    rides: list[tuple[Leg, str]] = []
    stop_times = feed.stop_times_by_trip.get(trip.trip_id, [])
    for board in stop_times:
        if board.stop_id not in origin_ids or not _pickup_allowed(board):
            continue
        for alight in stop_times:
            if alight.stop_sequence <= board.stop_sequence:
                continue
            if not _dropoff_allowed(alight):
                continue
            station_id = _station_id_for_stop(feed, alight.stop_id)
            if station_id is None or station_id == origin_station_id:
                continue
            leg = _make_leg(feed, trip, board, alight)
            if leg is not None:
                rides.append((leg, station_id))
    return rides


def _rides_to_destination(
    feed: Feed,
    trip: Trip,
    destination_ids: set[str],
    destination_station_id: str,
    arrive_by_seconds: int,
) -> list[tuple[Leg, str]]:
    """Return rides that board before the destination and arrive by the limit."""
    rides: list[tuple[Leg, str]] = []
    stop_times = feed.stop_times_by_trip.get(trip.trip_id, [])
    for alight in stop_times:
        if alight.stop_id not in destination_ids:
            continue
        if not _dropoff_allowed(alight):
            continue
        if alight.arrival_seconds > arrive_by_seconds:
            continue
        for board in stop_times:
            if board.stop_sequence >= alight.stop_sequence:
                continue
            if not _pickup_allowed(board):
                continue
            station_id = _station_id_for_stop(feed, board.stop_id)
            if station_id is None or station_id == destination_station_id:
                continue
            leg = _make_leg(feed, trip, board, alight)
            if leg is not None:
                rides.append((leg, station_id))
    return rides


def _make_leg(
    feed: Feed, trip: Trip, board: StopTime, alight: StopTime
) -> Leg | None:
    route = feed.routes.get(trip.route_id)
    board_stop = feed.stops.get(board.stop_id)
    alight_stop = feed.stops.get(alight.stop_id)
    if route is None or board_stop is None or alight_stop is None:
        return None

    stops: list[Stop] = []
    for stop_time in feed.stop_times_by_trip.get(trip.trip_id, []):
        if stop_time.stop_sequence < board.stop_sequence:
            continue
        if stop_time.stop_sequence > alight.stop_sequence:
            continue
        stop = feed.stops.get(stop_time.stop_id)
        if stop is not None:
            stops.append(stop)

    return Leg(
        trip=trip,
        route=route,
        board_stop=board_stop,
        alight_stop=alight_stop,
        departure_seconds=board.departure_seconds,
        arrival_seconds=alight.arrival_seconds,
        stops=tuple(stops),
        headsign=_headsign(trip, board),
        direction_id=trip.direction_id,
    )


def _add_itinerary(
    itineraries: list[Itinerary],
    seen: set[tuple[tuple[str, str, str], ...]],
    itinerary: Itinerary,
) -> None:
    key = tuple(
        (leg.trip.trip_id, leg.board_stop.stop_id, leg.alight_stop.stop_id)
        for leg in itinerary.legs
    )
    if key in seen:
        return
    seen.add(key)
    itineraries.append(itinerary)


def _station_id_for_stop(feed: Feed, stop_id: str) -> str | None:
    stop = feed.stops.get(stop_id)
    if stop is None:
        return None
    return feed.station_for(stop).stop_id


def _headsign(trip: Trip, stop_time: StopTime) -> str | None:
    if stop_time.stop_headsign:
        return stop_time.stop_headsign
    return trip.trip_headsign


def _pickup_allowed(stop_time: StopTime) -> bool:
    return stop_time.pickup_type != 1


def _dropoff_allowed(stop_time: StopTime) -> bool:
    return stop_time.drop_off_type != 1
