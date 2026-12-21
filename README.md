# leave-by

leave-by is a CLI that answers questions like "What's the latest I can leave to get to campus by 3:10?" using a public BART GTFS snapshot. It is meant to run fully offline in tests, with no API key.

The `leave-by` command takes an origin, a destination, and an `--arrive-by` time. It prints the latest departure that still arrives on time, the full itinerary, and a backup if you miss that train. Station lookup accepts an abbreviation such as `DBRK` or a partial name such as `berkeley`. An origin can also be a coordinate, either as `lat,lon` or with `--origin-lat` and `--origin-lon`. The CLI then picks the nearest station with haversine distance and a walking speed of 1.4 m/s.

The package can load a GTFS directory or zip with a small standard-library parser. It reads `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`, `calendar.txt`, and optional `calendar_dates.txt`. Stop lookup prefers parent stations over platform stops.

Timetable helpers live in `leaveby.queries`. `active_service_ids` applies the weekly calendar and `calendar_dates.txt` exceptions. `departures_from` lists trains leaving a station, including its platform stops, after a service-day time. `itineraries_arriving_by` finds direct trips and one-transfer trips that reach a destination by a given time. Query times are seconds since the start of the service day, so values at or after `24:00:00` stay on that same day.

A later milestone will add `leave-by fetch` to download a current zip. Class calendars and a local web view are also left for later.

## Data source

Schedules come from BART's public GTFS feed:

- Developer page: https://www.bart.gov/schedules/developers/gtfs
- Feed zip: https://www.bart.gov/dev/schedules/google_transit.zip

Use of the feed follows the [BART Developer License Agreement](https://www.bart.gov/schedules/developers/developer-license-agreement). The data is provided as-is, BART can change or withdraw it, and official BART logos and the system map are not used here.

Tests use a vendored snapshot under `tests/fixtures/gtfs/`. That fixture is a trimmed copy of the public feed: Downtown Berkeley (DBRK), MacArthur (MCAR), Embarcadero (EMBR), and Richmond (RICH), plus a small set of weekday trips that connect them. The full feed zip is not committed.

The fixture weekday service is active on Monday through Friday from 2026-08-10 through 2027-01-08, except for the holiday removals listed in `calendar_dates.txt`. Monday 2026-12-21 is one known active weekday in that window.

## Setup

Python 3.11 or newer is required.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Test and lint

```bash
make test
make lint
```

Or run the same checks directly:

```bash
python -m pytest
python -m ruff check .
```

CLI snapshot tests compare against golden files in `tests/snapshots/`. They set `NO_COLOR=1` and `TERM=dumb` so the output stays stable in CI.

## CLI

Pass `--feed` with a GTFS directory or zip, or set `LEAVE_BY_FEED`. If neither is set, the command looks for a `gtfs` directory in the current folder.

```bash
leave-by --help
leave-by --version

leave-by DBRK RICH --arrive-by 15:20 --date 2026-12-21 --feed tests/fixtures/gtfs
leave-by berkeley richmond --arrive-by 15:20 --date 2026-12-21 --feed tests/fixtures/gtfs --walk-min 8
leave-by 37.8715,-122.2681 RICH --arrive-by 15:20 --date 2026-12-21 --feed tests/fixtures/gtfs
leave-by DBRK RICH --arrive-by 15:20 --date 2026-12-21 --feed tests/fixtures/gtfs --json
```

`--date` defaults to today. `--walk-min` is the walk to the origin station. `--dest-walk-min` is the walk after leaving the destination station. If the origin is a coordinate and `--walk-min` is omitted, the walk time is estimated from the distance to the nearest station.

Sample output for the fixture query above:

```
Leave by 15:03 to reach Richmond by 15:20.
Date: 2026-12-21
From: Downtown Berkeley (DBRK)
To: Richmond (RICH)

Recommended itinerary
  15:03  Depart Downtown Berkeley on Orange-N toward Richmond
  15:17  Arrive Richmond
  Arrive at destination 15:17

Backup if you miss this train
  15:12  Depart Downtown Berkeley on Red-N toward Richmond
  15:25  Arrive Richmond
  Arrive at destination 15:25 (5 min after 15:20)
```

If no itinerary arrives on time, or if a station, time, or feed path is invalid, the command prints a short error and exits with a non-zero status.
