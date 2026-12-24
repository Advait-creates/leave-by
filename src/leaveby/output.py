"""Human-readable and JSON formatters for a leave-by plan."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from leaveby.gtfs import format_gtfs_time
from leaveby.ics import LOCAL_TZ, CalendarEvent, event_clock_seconds
from leaveby.models import Feed, Stop
from leaveby.planner import LeaveByPlan
from leaveby.queries import Itinerary, Leg

# --json field names. Keep these names stable; add fields instead of renaming.
ARRIVE_BY_JSON_FIELDS = (
    "arrive_by",
    "backup",
    "backup_note",
    "date",
    "dest_walk_min",
    "destination",
    "leave_by",
    "origin",
    "recommended",
    "walk_min",
)
CALENDAR_JSON_FIELDS = (
    "date",
    "dest_walk_min",
    "destination",
    "events",
    "origin",
    "walk_min",
)
ERROR_JSON_FIELDS = ("error",)


def format_clock(total_seconds: int) -> str:
    """Format seconds since service-day start as HH:MM."""
    sign = "-" if total_seconds < 0 else ""
    total_seconds = abs(total_seconds)
    hours, remainder = divmod(total_seconds, 3600)
    minutes, _seconds = divmod(remainder, 60)
    return f"{sign}{hours:02d}:{minutes:02d}"


def format_plan_text(
    plan: LeaveByPlan,
    feed: Feed,
    day: date,
    *,
    origin_distance_m: float | None = None,
) -> str:
    """Return a plain-text summary of the recommended trip and backup."""
    lines = [
        (
            f"Leave by {format_clock(plan.leave_by_seconds)} to reach "
            f"{plan.destination.stop_name} by "
            f"{format_clock(plan.arrive_by_seconds)}."
        ),
        f"Date: {day.isoformat()}",
        f"From: {_station_label(plan.origin)}",
        f"To: {_station_label(plan.destination)}",
        "",
        "Recommended itinerary",
    ]
    lines.extend(
        _itinerary_lines(
            plan.recommended,
            feed,
            walk_min=plan.walk_min,
            dest_walk_min=plan.dest_walk_min,
            leave_by_seconds=plan.leave_by_seconds,
            origin=plan.origin,
            destination=plan.destination,
            origin_distance_m=origin_distance_m,
        )
    )
    lines.append(
        "  Arrive at destination "
        f"{format_clock(plan.recommended_arrival_seconds)}"
    )
    lines.append("")
    lines.append("Backup if you miss this train")
    if plan.backup is None:
        lines.append("  No later train in this feed.")
    else:
        backup_leave = plan.backup.departure_seconds - plan.walk_min * 60
        lines.extend(
            _itinerary_lines(
                plan.backup,
                feed,
                walk_min=plan.walk_min,
                dest_walk_min=plan.dest_walk_min,
                leave_by_seconds=backup_leave,
                origin=plan.origin,
                destination=plan.destination,
                origin_distance_m=origin_distance_m,
            )
        )
        late = plan.backup_minutes_late or 0
        arrive_clock = format_clock(plan.backup_arrival_seconds or 0)
        if late:
            lines.append(
                f"  Arrive at destination {arrive_clock} "
                f"({late} min after "
                f"{format_clock(plan.arrive_by_seconds)})"
            )
        else:
            lines.append(f"  Arrive at destination {arrive_clock}")
    return "\n".join(lines) + "\n"


def format_plan_json(
    plan: LeaveByPlan,
    feed: Feed,
    day: date,
    *,
    origin_query: str,
    destination_query: str,
    origin_distance_m: float | None = None,
) -> str:
    """Return a stable JSON document for the same plan."""
    payload = plan_payload(
        plan,
        feed,
        day,
        origin_query=origin_query,
        destination_query=destination_query,
        origin_distance_m=origin_distance_m,
    )
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def plan_payload(
    plan: LeaveByPlan,
    feed: Feed,
    day: date,
    *,
    origin_query: str,
    destination_query: str,
    origin_distance_m: float | None = None,
) -> dict[str, Any]:
    """Return the JSON object used by arrive-by and calendar modes."""
    return {
        "arrive_by": format_gtfs_time(plan.arrive_by_seconds),
        "backup": _backup_payload(plan, feed, origin_distance_m),
        "backup_note": (
            None
            if plan.backup is not None
            else "No later train in this feed."
        ),
        "date": day.isoformat(),
        "dest_walk_min": plan.dest_walk_min,
        "destination": _stop_payload(plan.destination, destination_query),
        "leave_by": format_gtfs_time(plan.leave_by_seconds)
        if plan.leave_by_seconds >= 0
        else format_clock(plan.leave_by_seconds),
        "origin": _origin_payload(
            plan.origin, origin_query, origin_distance_m
        ),
        "recommended": _itinerary_payload(
            plan.recommended,
            feed,
            walk_min=plan.walk_min,
            dest_walk_min=plan.dest_walk_min,
            leave_by_seconds=plan.leave_by_seconds,
            origin=plan.origin,
            destination=plan.destination,
            destination_arrival_seconds=plan.recommended_arrival_seconds,
            origin_distance_m=origin_distance_m,
        ),
        "walk_min": plan.walk_min,
    }


def format_error_json(message: str) -> str:
    return json.dumps({"error": message}, indent=2, sort_keys=True) + "\n"


def format_calendar_text(
    day: date,
    origin: Stop,
    destination: Stop,
    items: list[tuple[CalendarEvent, LeaveByPlan | None, str | None]],
) -> str:
    """Return remaining classes and a leave-by time for each one."""
    if not items:
        return f"No remaining classes on {day.isoformat()}.\n"

    lines = [
        f"Remaining classes on {day.isoformat()}",
        f"From: {_station_label(origin)}",
        f"To: {_station_label(destination)}",
        "",
    ]
    for event, plan, error in items:
        clock = format_clock(event_clock_seconds(event))
        lines.append(f"{clock}  {event.summary}")
        if plan is None:
            lines.append(f"  {error or 'No itinerary arrives on time.'}")
        else:
            lines.append(
                f"  Leave by {format_clock(plan.leave_by_seconds)} "
                f"to arrive by {format_clock(plan.arrive_by_seconds)}."
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def format_calendar_json(
    day: date,
    origin: Stop,
    destination: Stop,
    items: list[tuple[CalendarEvent, LeaveByPlan | None, str | None]],
    feed: Feed,
    *,
    origin_query: str,
    destination_query: str,
    origin_distance_m: float | None = None,
    walk_min: int = 0,
    dest_walk_min: int = 0,
) -> str:
    """Return remaining classes as JSON, reusing the arrive-by plan shape."""
    document = calendar_payload(
        day,
        origin,
        destination,
        items,
        feed,
        origin_query=origin_query,
        destination_query=destination_query,
        origin_distance_m=origin_distance_m,
        walk_min=walk_min,
        dest_walk_min=dest_walk_min,
    )
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


def calendar_payload(
    day: date,
    origin: Stop,
    destination: Stop,
    items: list[tuple[CalendarEvent, LeaveByPlan | None, str | None]],
    feed: Feed,
    *,
    origin_query: str,
    destination_query: str,
    origin_distance_m: float | None = None,
    walk_min: int = 0,
    dest_walk_min: int = 0,
) -> dict[str, Any]:
    """Return the JSON object used by calendar mode."""
    events: list[dict[str, Any]] = []
    for event, plan, error in items:
        payload: dict[str, Any] = {
            "end": _event_end_clock(event),
            "start": format_gtfs_time(event_clock_seconds(event)),
            "summary": event.summary,
        }
        if plan is None:
            payload["error"] = error or "No itinerary arrives on time."
            payload["leave_by"] = None
            payload["plan"] = None
        else:
            nested = plan_payload(
                plan,
                feed,
                day,
                origin_query=origin_query,
                destination_query=destination_query,
                origin_distance_m=origin_distance_m,
            )
            payload["leave_by"] = nested["leave_by"]
            payload["plan"] = nested
        events.append(payload)

    document: dict[str, Any] = {
        "date": day.isoformat(),
        "dest_walk_min": dest_walk_min,
        "destination": _stop_payload(destination, destination_query),
        "events": events,
        "origin": _origin_payload(origin, origin_query, origin_distance_m),
        "walk_min": walk_min,
    }
    if not items:
        document["message"] = f"No remaining classes on {day.isoformat()}."
    return document


def _event_end_clock(event: CalendarEvent) -> str | None:
    if event.end is None or event.all_day:
        return None
    if not isinstance(event.end, datetime):
        return None
    local_end = event.end.astimezone(LOCAL_TZ)
    return format_gtfs_time(
        local_end.hour * 3600 + local_end.minute * 60 + local_end.second
    )



def _backup_payload(
    plan: LeaveByPlan,
    feed: Feed,
    origin_distance_m: float | None,
) -> dict[str, Any] | None:
    if plan.backup is None:
        return None
    backup_leave = plan.backup.departure_seconds - plan.walk_min * 60
    payload = _itinerary_payload(
        plan.backup,
        feed,
        walk_min=plan.walk_min,
        dest_walk_min=plan.dest_walk_min,
        leave_by_seconds=backup_leave,
        origin=plan.origin,
        destination=plan.destination,
        destination_arrival_seconds=plan.backup_arrival_seconds or 0,
        origin_distance_m=origin_distance_m,
    )
    payload["minutes_late"] = plan.backup_minutes_late
    return payload


def _itinerary_payload(
    itinerary: Itinerary,
    feed: Feed,
    *,
    walk_min: int,
    dest_walk_min: int,
    leave_by_seconds: int,
    origin: Stop,
    destination: Stop,
    destination_arrival_seconds: int,
    origin_distance_m: float | None,
) -> dict[str, Any]:
    legs: list[dict[str, Any]] = []
    if walk_min:
        walk_leg: dict[str, Any] = {
            "minutes": walk_min,
            "type": "walk",
            "from": "origin",
            "to": origin.stop_name,
        }
        if origin_distance_m is not None:
            walk_leg["distance_m"] = round(origin_distance_m)
        legs.append(walk_leg)

    for index, leg in enumerate(itinerary.legs):
        if index > 0:
            previous = itinerary.legs[index - 1]
            transfer_min = (
                leg.departure_seconds - previous.arrival_seconds
            ) // 60
            legs.append(
                {
                    "minutes": transfer_min,
                    "station": _station_name(feed, previous.alight_stop),
                    "type": "transfer",
                }
            )
        legs.append(_ride_payload(feed, leg))

    if dest_walk_min:
        legs.append(
            {
                "minutes": dest_walk_min,
                "type": "walk",
                "from": destination.stop_name,
                "to": "destination",
            }
        )

    return {
        "arrival": format_gtfs_time(itinerary.arrival_seconds),
        "departure": format_gtfs_time(itinerary.departure_seconds),
        "destination_arrival": format_gtfs_time(destination_arrival_seconds)
        if destination_arrival_seconds >= 0
        else format_clock(destination_arrival_seconds),
        "leave_by": format_gtfs_time(leave_by_seconds)
        if leave_by_seconds >= 0
        else format_clock(leave_by_seconds),
        "legs": legs,
        "transfers": itinerary.transfer_count,
    }


def _ride_payload(feed: Feed, leg: Leg) -> dict[str, Any]:
    route_name = leg.route.route_short_name or leg.route.route_id
    return {
        "alight": _station_name(feed, leg.alight_stop),
        "arrival": format_gtfs_time(leg.arrival_seconds),
        "board": _station_name(feed, leg.board_stop),
        "departure": format_gtfs_time(leg.departure_seconds),
        "headsign": leg.headsign,
        "route": route_name,
        "trip_id": leg.trip.trip_id,
        "type": "ride",
    }


def _itinerary_lines(
    itinerary: Itinerary,
    feed: Feed,
    *,
    walk_min: int,
    dest_walk_min: int,
    leave_by_seconds: int,
    origin: Stop,
    destination: Stop,
    origin_distance_m: float | None,
) -> list[str]:
    lines: list[str] = []
    if walk_min:
        walk = f"  {format_clock(leave_by_seconds)}  Walk {walk_min} min"
        if origin_distance_m is not None:
            walk += f" ({round(origin_distance_m)} m)"
        walk += f" to {origin.stop_name}"
        lines.append(walk)

    for index, leg in enumerate(itinerary.legs):
        if index > 0:
            previous = itinerary.legs[index - 1]
            transfer_min = (
                leg.departure_seconds - previous.arrival_seconds
            ) // 60
            station = _station_name(feed, previous.alight_stop)
            lines.append(
                f"  {format_clock(previous.arrival_seconds)}  "
                f"Transfer at {station} ({transfer_min} min)"
            )
        route_name = leg.route.route_short_name or leg.route.route_id
        headsign = f" toward {leg.headsign}" if leg.headsign else ""
        board = _station_name(feed, leg.board_stop)
        alight = _station_name(feed, leg.alight_stop)
        lines.append(
            f"  {format_clock(leg.departure_seconds)}  "
            f"Depart {board} on {route_name}{headsign}"
        )
        lines.append(
            f"  {format_clock(leg.arrival_seconds)}  Arrive {alight}"
        )

    if dest_walk_min:
        dest_leave = itinerary.arrival_seconds
        lines.append(
            f"  {format_clock(dest_leave)}  Walk {dest_walk_min} min "
            f"from {destination.stop_name}"
        )
    return lines


def _station_label(stop: Stop) -> str:
    return f"{stop.stop_name} ({stop.stop_id})"


def _station_name(feed: Feed, stop: Stop) -> str:
    return feed.station_for(stop).stop_name


def _stop_payload(stop: Stop, query: str) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": stop.stop_name,
        "query": query,
        "stop_id": stop.stop_id,
    }
    if stop.stop_lat is not None:
        payload["lat"] = stop.stop_lat
    if stop.stop_lon is not None:
        payload["lon"] = stop.stop_lon
    return payload


def _origin_payload(
    stop: Stop, query: str, origin_distance_m: float | None
) -> dict[str, Any]:
    payload = _stop_payload(stop, query)
    if origin_distance_m is not None:
        payload["distance_m"] = round(origin_distance_m)
    return payload
