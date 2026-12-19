"""Helpers for building tiny GTFS directories in tests."""

from pathlib import Path

STOPS_HEADER = (
    "stop_id,stop_code,stop_name,stop_desc,stop_lat,stop_lon,zone_id,"
    "stop_url,location_type,parent_station,platform_code\n"
)
ROUTES_HEADER = (
    "route_id,route_short_name,route_long_name,route_desc,route_type,"
    "route_url,route_color,route_text_color\n"
)
TRIPS_HEADER = (
    "route_id,service_id,trip_id,trip_headsign,direction_id,block_id,"
    "shape_id,trip_load_information,wheelchair_accessible,bikes_allowed\n"
)
STOP_TIMES_HEADER = (
    "trip_id,arrival_time,departure_time,stop_id,stop_sequence,stop_headsign,"
    "pickup_type,drop_off_type,shape_dist_traveled\n"
)
CALENDAR_HEADER = (
    "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
    "start_date,end_date\n"
)
CALENDAR_DATES_HEADER = "service_id,date,exception_type\n"


def write_feed(
    directory: Path,
    *,
    stops: str,
    routes: str | None = None,
    trips: str | None = None,
    stop_times: str | None = None,
    calendar: str | None = None,
    calendar_dates: str | None = None,
    include_calendar_dates: bool = True,
) -> Path:
    """Write a small GTFS directory, filling unused tables with one dummy row."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "stops.txt").write_text(STOPS_HEADER + stops, encoding="utf-8")
    (directory / "routes.txt").write_text(
        ROUTES_HEADER
        + (
            routes
            if routes is not None
            else "1,Red,Red Line,,1,,,FF0000,FFFFFF\n"
        ),
        encoding="utf-8",
    )
    (directory / "trips.txt").write_text(
        TRIPS_HEADER
        + (trips if trips is not None else "1,WKDY,T1,Downtown,0,,,,1,1\n"),
        encoding="utf-8",
    )
    (directory / "stop_times.txt").write_text(
        STOP_TIMES_HEADER
        + (
            stop_times
            if stop_times is not None
            else "T1,25:10:00,25:11:00,S1,1,,,,\n"
        ),
        encoding="utf-8",
    )
    (directory / "calendar.txt").write_text(
        CALENDAR_HEADER
        + (
            calendar
            if calendar is not None
            else "WKDY,1,1,1,1,1,0,0,20260810,20270108\n"
        ),
        encoding="utf-8",
    )
    if include_calendar_dates:
        (directory / "calendar_dates.txt").write_text(
            CALENDAR_DATES_HEADER
            + (
                calendar_dates
                if calendar_dates is not None
                else "WKDY,20261225,2\n"
            ),
            encoding="utf-8",
        )
    return directory
