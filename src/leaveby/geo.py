"""Distance and walking helpers for origin coordinates."""

from __future__ import annotations

import math

from leaveby.models import Feed, Stop

# Typical walking speed, about 5 km/h.
WALK_SPEED_MPS = 1.4
EARTH_RADIUS_M = 6_371_000


def haversine_meters(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Return the great-circle distance between two WGS84 points in meters."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def walk_minutes_for_distance(
    distance_m: float, *, speed_mps: float = WALK_SPEED_MPS
) -> int:
    """Convert a walking distance to whole minutes, rounding up."""
    if distance_m <= 0:
        return 0
    if speed_mps <= 0:
        raise ValueError("Walk speed must be positive")
    seconds = distance_m / speed_mps
    return math.ceil(seconds / 60)


def nearest_station(
    feed: Feed, lat: float, lon: float
) -> tuple[Stop, float]:
    """Return the closest parent station and the distance in meters.

    Stations without coordinates are skipped. Ties go to the smaller stop id
    so the choice stays stable.
    """
    best: tuple[Stop, float] | None = None
    for station in feed.stations():
        if station.stop_lat is None or station.stop_lon is None:
            continue
        distance = haversine_meters(
            lat, lon, station.stop_lat, station.stop_lon
        )
        if best is None:
            best = (station, distance)
            continue
        best_station, best_distance = best
        if distance < best_distance or (
            distance == best_distance and station.stop_id < best_station.stop_id
        ):
            best = (station, distance)
    if best is None:
        raise ValueError("Feed has no stations with coordinates")
    return best
