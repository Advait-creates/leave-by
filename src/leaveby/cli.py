"""Command-line entry point for leave-by."""

from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path

import typer

from leaveby import __version__
from leaveby.geo import nearest_station, walk_minutes_for_distance
from leaveby.gtfs import GtfsError, GtfsLoadError, load_feed, parse_gtfs_time
from leaveby.output import format_error_json, format_plan_json, format_plan_text
from leaveby.planner import NoItineraryError, plan_leave_by

FEED_ENV_VAR = "LEAVE_BY_FEED"
DEFAULT_FEED_PATH = "gtfs"

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    help="Find the latest BART departure that still gets you there on time.",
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
            "GTFS directory or zip. Defaults to $LEAVE_BY_FEED, then ./gtfs."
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
    version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="Show the version and exit.",
    ),
) -> None:
    """Find the latest BART departure that still gets you there on time."""
    if (
        origin is None
        and destination is None
        and arrive_by is None
        and origin_lat is None
        and origin_lon is None
        and not json_output
    ):
        typer.echo(ctx.get_help())
        raise typer.Exit()
    try:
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
    arrive_by_seconds = _parse_clock(arrive_by)
    service_day = _parse_day(day)
    if dest_walk_min < 0:
        raise _CliError("--dest-walk-min cannot be negative.")
    if walk_min is not None and walk_min < 0:
        raise _CliError("--walk-min cannot be negative.")

    feed_path = _resolve_feed_path(feed)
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


def _parse_clock(value: str) -> int:
    text = value.strip()
    parts = text.split(":")
    if len(parts) == 2:
        text = f"{parts[0]}:{parts[1]}:00"
    try:
        return parse_gtfs_time(text)
    except GtfsLoadError as exc:
        raise _CliError(
            f"Invalid --arrive-by {value!r}. Use HH:MM or HH:MM:SS."
        ) from exc


def _parse_day(value: str | None) -> date:
    if value is None:
        return date.today()
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise _CliError(
            f"Invalid --date {value!r}. Use YYYY-MM-DD."
        ) from exc


def _resolve_feed_path(feed: str | None) -> Path:
    if feed:
        return Path(feed).expanduser()
    env_feed = os.environ.get(FEED_ENV_VAR)
    if env_feed:
        return Path(env_feed).expanduser()
    return Path(DEFAULT_FEED_PATH)


def _fail(message: str, *, json_output: bool, code: int) -> None:
    if json_output:
        typer.echo(format_error_json(message), nl=False)
    else:
        typer.echo(message, err=True)
    raise typer.Exit(code)
