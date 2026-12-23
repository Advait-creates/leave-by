"""Command-line entry point for leave-by."""

from __future__ import annotations

import sys
from datetime import date, datetime, time
from pathlib import Path

import typer

from leaveby import __version__
from leaveby.feed import cached_feed_path, resolve_feed_path
from leaveby.fetch import FetchError, fetch_feed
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
from leaveby.models import Feed
from leaveby.output import (
    format_calendar_json,
    format_calendar_text,
    format_error_json,
    format_plan_json,
    format_plan_text,
)
from leaveby.planner import LeaveByPlan, NoItineraryError, plan_leave_by

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    help="Find the latest BART departure that still gets you there on time.",
)
fetch_app = typer.Typer(
    add_completion=False,
    pretty_exceptions_enable=False,
    help="Download the public BART GTFS zip into the local cache.",
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.command()
def main(
    ctx: typer.Context,
    origin: str | None = typer.Argument(
        None,
        help="Origin station abbreviation, name, or lat,lon.",
    ),
    destination: str | None = typer.Argument(
        None,
        help="Destination station abbreviation or name.",
    ),
    arrive_by: str | None = typer.Option(
        None,
        "--arrive-by",
        help="Arrival time as HH:MM or HH:MM:SS.",
    ),
    day: str | None = typer.Option(
        None,
        "--date",
        help="Service date as YYYY-MM-DD. Defaults to today.",
    ),
    feed: str | None = typer.Option(
        None,
        "--feed",
        help=(
            "GTFS directory or zip. Defaults to $LEAVE_BY_FEED, then the "
            "fetched cache, then the vendored fixture."
        ),
    ),
    walk_min: int | None = typer.Option(
        None,
        "--walk-min",
        help="Walk minutes to the origin station.",
    ),
    dest_walk_min: int = typer.Option(
        0,
        "--dest-walk-min",
        help="Walk minutes from the destination station.",
    ),
    origin_lat: float | None = typer.Option(
        None,
        "--origin-lat",
        help="Origin latitude. Use with --origin-lon.",
    ),
    origin_lon: float | None = typer.Option(
        None,
        "--origin-lon",
        help="Origin longitude. Use with --origin-lat.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Print machine-readable JSON instead of the text summary.",
    ),
    calendar: str | None = typer.Option(
        None,
        "--calendar",
        help="iCalendar file with class times. Lists remaining leave-by times.",
    ),
    from_station: str | None = typer.Option(
        None,
        "--from",
        help="Origin station or lat,lon for calendar mode.",
    ),
    to_station: str | None = typer.Option(
        None,
        "--to",
        help="Campus station for calendar mode.",
    ),
    now: str | None = typer.Option(
        None,
        "--now",
        help="Clock time as HH:MM for remaining classes. Defaults to now.",
    ),
    version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="Show the version and exit.",
    ),
) -> None:
    """Find the latest BART departure that still gets you there on time.

    Run leave-by fetch to download a current BART GTFS zip.
    """
    if (
        origin is None
        and destination is None
        and arrive_by is None
        and origin_lat is None
        and origin_lon is None
        and calendar is None
        and from_station is None
        and to_station is None
        and now is None
        and not json_output
    ):
        typer.echo(ctx.get_help())
        raise typer.Exit()
    try:
        if calendar is not None:
            _run_calendar(
                origin=origin,
                destination=destination,
                arrive_by=arrive_by,
                day=day,
                feed=feed,
                walk_min=walk_min,
                dest_walk_min=dest_walk_min,
                origin_lat=origin_lat,
                origin_lon=origin_lon,
                json_output=json_output,
                calendar=calendar,
                from_station=from_station,
                to_station=to_station,
                now=now,
            )
            return
        if from_station is not None or to_station is not None or now is not None:
            raise _CliError(
                "--from, --to, and --now are only used with --calendar."
            )
        _run_query(
            origin=origin,
            destination=destination,
            arrive_by=arrive_by,
            day=day,
            feed=feed,
            walk_min=walk_min,
            dest_walk_min=dest_walk_min,
            origin_lat=origin_lat,
            origin_lon=origin_lon,
            json_output=json_output,
        )
    except typer.Exit:
        raise
    except _CliError as exc:
        _fail(exc.message, json_output=json_output, code=exc.code)


@fetch_app.callback(invoke_without_command=True)
def fetch(
    output: str | None = typer.Option(
        None,
        "--output",
        help="Where to save the zip. Defaults to the user cache directory.",
    ),
) -> None:
    """Download the public BART GTFS zip into the local cache."""
    destination = Path(output).expanduser() if output else cached_feed_path()
    try:
        saved = fetch_feed(destination)
    except FetchError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Saved BART GTFS feed to {saved}")


def run() -> None:
    """Console entry point. `leave-by fetch` is handled before the query CLI."""
    argv = sys.argv[1:]
    if argv and argv[0] == "fetch":
        fetch_app(args=argv[1:], prog_name="leave-by fetch")
        return
    app()


class _CliError(Exception):
    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


def _run_query(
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
    json_output: bool,
) -> None:
    origin_text, destination_text, coord = _resolve_places(
        origin, destination, origin_lat, origin_lon
    )
    if arrive_by is None:
        raise _CliError("Missing --arrive-by.")
    arrive_by_seconds = _parse_arrive_by(arrive_by)
    service_day = _parse_day(day)
    if dest_walk_min < 0:
        raise _CliError("--dest-walk-min cannot be negative.")
    if walk_min is not None and walk_min < 0:
        raise _CliError("--walk-min cannot be negative.")

    loaded, origin_query, resolved_walk, origin_distance_m = _load_and_resolve_origin(
        feed,
        origin_text,
        coord,
        walk_min,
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
        raise _CliError(str(exc), code=1) from exc
    except GtfsError as exc:
        raise _CliError(str(exc)) from exc

    if json_output:
        typer.echo(
            format_plan_json(
                plan,
                loaded,
                service_day,
                origin_query=origin_text,
                destination_query=destination_text,
                origin_distance_m=origin_distance_m,
            ),
            nl=False,
        )
        return

    typer.echo(
        format_plan_text(
            plan,
            loaded,
            service_day,
            origin_distance_m=origin_distance_m,
        ),
        nl=False,
    )


def _run_calendar(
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
    json_output: bool,
    calendar: str,
    from_station: str | None,
    to_station: str | None,
    now: str | None,
) -> None:
    if arrive_by is not None:
        raise _CliError("Use --arrive-by or --calendar, not both.")
    if from_station is not None and origin is not None:
        raise _CliError("Pass the origin as --from or as a station, not both.")
    if to_station is not None and destination is not None:
        raise _CliError("Pass the destination as --to or as a station, not both.")

    origin_arg = from_station if from_station is not None else origin
    destination_arg = to_station if to_station is not None else destination
    origin_text, destination_text, coord = _resolve_places(
        origin_arg, destination_arg, origin_lat, origin_lon
    )
    if dest_walk_min < 0:
        raise _CliError("--dest-walk-min cannot be negative.")
    if walk_min is not None and walk_min < 0:
        raise _CliError("--walk-min cannot be negative.")

    service_day = _parse_calendar_day(day)
    cutoff = _calendar_cutoff(service_day, now)

    try:
        events = load_calendar(calendar)
    except IcsError as exc:
        raise _CliError(str(exc)) from exc

    remaining = remaining_events(events, service_day, cutoff)
    loaded, origin_query, resolved_walk, origin_distance_m = _load_and_resolve_origin(
        feed,
        origin_text,
        coord,
        walk_min,
    )

    try:
        origin_stop = loaded.station_for(lookup_stop(loaded, origin_query))
        destination_stop = loaded.station_for(
            lookup_stop(loaded, destination_text)
        )
    except GtfsError as exc:
        raise _CliError(str(exc)) from exc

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
            raise _CliError(str(exc)) from exc
        items.append((event, plan, None))

    if json_output:
        typer.echo(
            format_calendar_json(
                service_day,
                origin_stop,
                destination_stop,
                items,
                loaded,
                origin_query=origin_text,
                destination_query=destination_text,
                origin_distance_m=origin_distance_m,
                walk_min=resolved_walk,
                dest_walk_min=dest_walk_min,
            ),
            nl=False,
        )
        return

    typer.echo(
        format_calendar_text(
            service_day, origin_stop, destination_stop, items
        ),
        nl=False,
    )


def _load_and_resolve_origin(
    feed: str | None,
    origin_text: str,
    coord: tuple[float, float] | None,
    walk_min: int | None,
) -> tuple[Feed, str, int, float | None]:
    feed_path = resolve_feed_path(feed)
    try:
        loaded = load_feed(feed_path)
    except GtfsLoadError as exc:
        raise _CliError(str(exc)) from exc

    origin_distance_m: float | None = None
    origin_query = origin_text
    resolved_walk = 0 if walk_min is None else walk_min

    if coord is not None:
        lat, lon = coord
        try:
            station, origin_distance_m = nearest_station(loaded, lat, lon)
        except ValueError as exc:
            raise _CliError(str(exc)) from exc
        origin_query = station.stop_id
        if walk_min is None:
            resolved_walk = walk_minutes_for_distance(origin_distance_m)

    return loaded, origin_query, resolved_walk, origin_distance_m


def _resolve_places(
    origin: str | None,
    destination: str | None,
    origin_lat: float | None,
    origin_lon: float | None,
) -> tuple[str, str, tuple[float, float] | None]:
    flags_given = origin_lat is not None or origin_lon is not None
    if flags_given and (origin_lat is None or origin_lon is None):
        raise _CliError("Pass both --origin-lat and --origin-lon.")
    if flags_given:
        _validate_coord(origin_lat, origin_lon)

    origin_coord = _parse_lat_lon(origin) if origin is not None else None
    if origin_coord is not None and flags_given:
        raise _CliError(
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
            raise _CliError("Missing destination station.")
        if origin is not None:
            raise _CliError(
                "Do not pass an origin station together with "
                "--origin-lat/--origin-lon."
            )
        return f"{origin_lat},{origin_lon}", destination, coord

    if origin_coord is not None:
        if destination is None:
            raise _CliError("Missing destination station.")
        lat, lon = origin_coord
        _validate_coord(lat, lon)
        return origin or "", destination, origin_coord

    if origin is None or destination is None:
        raise _CliError("Pass an origin and a destination station.")
    return origin, destination, None


def _parse_lat_lon(text: str) -> tuple[float, float] | None:
    if "," not in text:
        return None
    left, right = text.split(",", 1)
    try:
        return float(left.strip()), float(right.strip())
    except ValueError:
        return None


def _validate_coord(lat: float | None, lon: float | None) -> None:
    if lat is None or lon is None:
        raise _CliError("Pass both latitude and longitude.")
    if lat < -90 or lat > 90:
        raise _CliError(f"Latitude {lat} is out of range.")
    if lon < -180 or lon > 180:
        raise _CliError(f"Longitude {lon} is out of range.")


def _parse_arrive_by(value: str) -> int:
    return _parse_clock(value, flag="--arrive-by", allow_next_day=True)


def _parse_clock(
    value: str, *, flag: str, allow_next_day: bool = False
) -> int:
    text = value.strip()
    parts = text.split(":")
    if len(parts) == 2:
        text = f"{parts[0]}:{parts[1]}:00"
    try:
        seconds = parse_gtfs_time(text)
    except GtfsLoadError as exc:
        raise _CliError(
            f"Invalid {flag} {value!r}. Use HH:MM or HH:MM:SS."
        ) from exc
    if not allow_next_day and seconds >= 24 * 3600:
        raise _CliError(f"Invalid {flag} {value!r}. Use HH:MM or HH:MM:SS.")
    return seconds


def _parse_day(value: str | None) -> date:
    if value is None:
        return date.today()
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise _CliError(
            f"Invalid --date {value!r}. Use YYYY-MM-DD."
        ) from exc


def _parse_calendar_day(value: str | None) -> date:
    if value is None:
        return datetime.now(LOCAL_TZ).date()
    return _parse_day(value)


def _calendar_cutoff(day: date, now: str | None) -> datetime:
    if now is None:
        return datetime.now(LOCAL_TZ)
    seconds = _parse_clock(now, flag="--now")
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return combine_day_and_clock(day, time(hours, minutes, secs))


def _fail(message: str, *, json_output: bool, code: int) -> None:
    if json_output:
        typer.echo(format_error_json(message), nl=False)
    else:
        typer.echo(message, err=True)
    raise typer.Exit(code)
