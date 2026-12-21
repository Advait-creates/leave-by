"""Choose the latest itinerary that still arrives on time."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leaveby.gtfs import lookup_stop
from leaveby.models import Feed, Stop
from leaveby.queries import Itinerary, itineraries_arriving_by

# Large enough to include trips that continue after midnight.
END_OF_SERVICE_SECONDS = 48 * 3600


@dataclass(frozen=True)
class LeaveByPlan:
    """Recommended itinerary, optional backup, and walk buffers."""

    origin: Stop
    destination: Stop
    walk_min: int
    dest_walk_min: int
    recommended: Itinerary
    backup: Itinerary | None
    leave_by_seconds: int
    arrive_by_seconds: int
    recommended_arrival_seconds: int
    backup_arrival_seconds: int | None
    backup_minutes_late: int | None


class NoItineraryError(Exception):
    """Raised when no itinerary arrives by the requested time."""


def plan_leave_by(
    feed: Feed,
    origin_query: str,
    destination_query: str,
    day: date,
    arrive_by_seconds: int,
    *,
    walk_min: int = 0,
    dest_walk_min: int = 0,
) -> LeaveByPlan:
    """Return the latest itinerary that still meets the arrive-by time.

    Walk minutes to the origin station shift the leave-by clock earlier.
    Destination walk minutes are added after the train arrival, so the
    train itself must arrive that much sooner.
    """
    if walk_min < 0 or dest_walk_min < 0:
        raise ValueError("Walk minutes cannot be negative")

    origin = feed.station_for(lookup_stop(feed, origin_query))
    destination = feed.station_for(lookup_stop(feed, destination_query))
    if origin.stop_id == destination.stop_id:
        raise NoItineraryError("Origin and destination are the same station")

    train_arrive_by = arrive_by_seconds - dest_walk_min * 60
    on_time = itineraries_arriving_by(
        feed,
        origin.stop_id,
        destination.stop_id,
        day,
        train_arrive_by,
    )
    if not on_time:
        raise NoItineraryError(
            "No itinerary arrives at "
            f"{destination.stop_name} by the requested time."
        )

    recommended = _best_itinerary(on_time, prefer_late_departure=True)
    all_itineraries = itineraries_arriving_by(
        feed,
        origin.stop_id,
        destination.stop_id,
        day,
        END_OF_SERVICE_SECONDS,
    )
    later = [
        itinerary
        for itinerary in all_itineraries
        if itinerary.departure_seconds > recommended.departure_seconds
    ]
    backup = (
        _best_itinerary(later, prefer_late_departure=False) if later else None
    )

    dest_walk_seconds = dest_walk_min * 60
    recommended_arrival = recommended.arrival_seconds + dest_walk_seconds
    backup_arrival = (
        None if backup is None else backup.arrival_seconds + dest_walk_seconds
    )
    backup_late = None
    if backup_arrival is not None:
        backup_late = max(
            0, ceil_minutes(backup_arrival - arrive_by_seconds)
        )

    return LeaveByPlan(
        origin=origin,
        destination=destination,
        walk_min=walk_min,
        dest_walk_min=dest_walk_min,
        recommended=recommended,
        backup=backup,
        leave_by_seconds=recommended.departure_seconds - walk_min * 60,
        arrive_by_seconds=arrive_by_seconds,
        recommended_arrival_seconds=recommended_arrival,
        backup_arrival_seconds=backup_arrival,
        backup_minutes_late=backup_late,
    )


def ceil_minutes(delta_seconds: int) -> int:
    """Convert a late duration to whole minutes, rounding up."""
    if delta_seconds <= 0:
        return 0
    return (delta_seconds + 59) // 60


def _best_itinerary(
    itineraries: list[Itinerary], *, prefer_late_departure: bool
) -> Itinerary:
    """Pick one itinerary from a non-empty list.

    Recommended trips use the latest departure. Backup trips use the next
    departure after that. Ties go to the earlier arrival, then fewer
    transfers, then trip ids.
    """
    if prefer_late_departure:
        return max(
            itineraries,
            key=lambda item: (
                item.departure_seconds,
                -item.arrival_seconds,
                -item.transfer_count,
                tuple(leg.trip.trip_id for leg in item.legs),
            ),
        )
    return min(
        itineraries,
        key=lambda item: (
            item.departure_seconds,
            item.arrival_seconds,
            item.transfer_count,
            tuple(leg.trip.trip_id for leg in item.legs),
        ),
    )
