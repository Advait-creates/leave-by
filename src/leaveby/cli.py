"""Command-line entry point for leave-by."""

from __future__ import annotations

import sys
from pathlib import Path

import typer

from leaveby import __version__
from leaveby.feed import cached_feed_path
from leaveby.fetch import FetchError, fetch_feed
from leaveby.output import (
    format_calendar_json,
    format_calendar_text,
    format_error_json,
    format_plan_json,
    format_plan_text,
)
from leaveby.serve import DEFAULT_HOST, DEFAULT_PORT, ServeError, run_server
from leaveby.service import QueryError, execute_arrive_by, execute_calendar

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
    epilog=(
        "Examples:\n\n"
        "  leave-by fetch\n\n"
        "  leave-by fetch --output ./google_transit.zip"
    ),
)
serve_app = typer.Typer(
    add_completion=False,
    pretty_exceptions_enable=False,
    help="Serve the same leave-by queries as a localhost JSON API.",
    epilog=(
        "Examples:\n\n"
        "  leave-by serve\n\n"
        "  leave-by serve --port 8080 --feed tests/fixtures/gtfs\n\n"
        "  curl http://127.0.0.1:8000/health"
    ),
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

    Examples:

      leave-by DBRK RICH --arrive-by 15:20 --date 2026-12-21

      leave-by 37.8715,-122.2681 RICH --arrive-by 15:20

      leave-by --origin-lat 37.8715 --origin-lon -122.2681 RICH --arrive-by 15:20

      leave-by DBRK RICH --arrive-by 15:20 --json

      leave-by --calendar tests/fixtures/classes.ics --from RICH --to DBRK

      leave-by fetch

      leave-by serve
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
            raise QueryError(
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
    except QueryError as exc:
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


@serve_app.callback(invoke_without_command=True)
def serve(
    host: str = typer.Option(
        DEFAULT_HOST,
        "--host",
        help="Bind address. Only loopback addresses are allowed.",
    ),
    port: int = typer.Option(
        DEFAULT_PORT,
        "--port",
        help="TCP port. Defaults to 8000.",
    ),
    feed: str | None = typer.Option(
        None,
        "--feed",
        help=(
            "GTFS directory or zip used when a request omits feed. "
            "Same lookup order as the CLI when omitted."
        ),
    ),
) -> None:
    """Serve leave-by queries as JSON on localhost."""
    try:
        run_server(host=host, port=port, feed=feed)
    except ServeError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc


def run() -> None:
    """Console entry point. fetch and serve are handled before the query CLI."""
    argv = sys.argv[1:]
    if argv and argv[0] == "fetch":
        fetch_app(args=argv[1:], prog_name="leave-by fetch")
        return
    if argv and argv[0] == "serve":
        serve_app(args=argv[1:], prog_name="leave-by serve")
        return
    app()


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
    result = execute_arrive_by(
        origin=origin,
        destination=destination,
        arrive_by=arrive_by,
        day=day,
        feed=feed,
        walk_min=walk_min,
        dest_walk_min=dest_walk_min,
        origin_lat=origin_lat,
        origin_lon=origin_lon,
    )
    if json_output:
        typer.echo(
            format_plan_json(
                result.plan,
                result.feed,
                result.day,
                origin_query=result.origin_query,
                destination_query=result.destination_query,
                origin_distance_m=result.origin_distance_m,
            ),
            nl=False,
        )
        return

    typer.echo(
        format_plan_text(
            result.plan,
            result.feed,
            result.day,
            origin_distance_m=result.origin_distance_m,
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
    result = execute_calendar(
        origin=origin,
        destination=destination,
        arrive_by=arrive_by,
        day=day,
        feed=feed,
        walk_min=walk_min,
        dest_walk_min=dest_walk_min,
        origin_lat=origin_lat,
        origin_lon=origin_lon,
        calendar=calendar,
        from_station=from_station,
        to_station=to_station,
        now=now,
    )
    if json_output:
        typer.echo(
            format_calendar_json(
                result.day,
                result.origin,
                result.destination,
                result.items,
                result.feed,
                origin_query=result.origin_query,
                destination_query=result.destination_query,
                origin_distance_m=result.origin_distance_m,
                walk_min=result.walk_min,
                dest_walk_min=result.dest_walk_min,
            ),
            nl=False,
        )
        return

    typer.echo(
        format_calendar_text(
            result.day, result.origin, result.destination, result.items
        ),
        nl=False,
    )


def _fail(message: str, *, json_output: bool, code: int) -> None:
    if json_output:
        typer.echo(format_error_json(message), nl=False)
    else:
        typer.echo(message, err=True)
    raise typer.Exit(code)
