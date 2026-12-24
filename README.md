# leave-by

leave-by is a CLI that answers questions like "What's the latest I can leave to get to campus by 3:10?" using a public BART GTFS snapshot. It is meant to run fully offline in tests, with no API key.

The `leave-by` command takes an origin, a destination, and an `--arrive-by` time. It prints the latest departure that still arrives on time, the full itinerary, and a backup if you miss that train. Station lookup accepts an abbreviation such as `DBRK` or a partial name such as `berkeley`. An origin can also be a coordinate, either as `lat,lon` or with `--origin-lat` and `--origin-lon`. The CLI then picks the nearest station with haversine distance and a walking speed of 1.4 m/s.

The package can load a GTFS directory or zip with a small standard-library parser. It reads `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`, `calendar.txt`, and optional `calendar_dates.txt`. Stop lookup prefers parent stations over platform stops.

Timetable helpers live in `leaveby.queries`. `active_service_ids` applies the weekly calendar and `calendar_dates.txt` exceptions. `departures_from` lists trains leaving a station, including its platform stops, after a service-day time. `itineraries_arriving_by` finds direct trips and one-transfer trips that reach a destination by a given time. Query times are seconds since the start of the service day, so values at or after `24:00:00` stay on that same day.

Calendar mode reads a local `.ics` file and prints a leave-by time for each remaining class. All-day events are skipped. Timed events may use UTC, `TZID=America/Los_Angeles`, or a floating local time, which is treated as Berkeley time.

`leave-by fetch` downloads the public BART GTFS zip into a local cache. Normal commands stay offline and use a local snapshot.

`leave-by serve` starts a small JSON API on localhost. It wraps the same query functions as the CLI and refuses to bind to a non-loopback address.

## Highlights

- Standard-library GTFS parser loads a directory or zip of the six schedule tables, and stop lookup prefers parent stations over platform stops.
- Timetable queries store times as seconds since service-day start, so a `25:10:00` arrival stays on that same service day.
- Arrive-by planning returns the latest on-time departure plus a backup. On the vendored fixture, DBRK to RICH arriving by 15:20 on 2026-12-21 leaves at 15:03, with a 15:12 backup that is 5 minutes late.
- Feed lookup never downloads: `--feed`, then `LEAVE_BY_FEED`, then the fetched cache, then the vendored fixture. `leave-by fetch` replaces the cache only after the download is a zip with the expected GTFS files.
- Tests run offline against that fixture. `leave-by serve` binds to loopback only and returns the same JSON field names as `--json`.

## Architecture

```mermaid
flowchart TD
  CLI[leave-by CLI] --> Service[shared query helpers]
  Serve[leave-by serve] --> Service
  Service --> Feed[feed lookup]
  Feed --> Parser[GTFS parser]
  Parser --> Queries[timetable queries]
  Queries --> Planner[leave-by planner]
  Calendar[ICS calendar] --> Service
  Fetch[leave-by fetch] --> Cache[local zip cache]
  Cache --> Feed
```

The parser reads a GTFS directory or zip into typed stops, routes, trips, stop times, and calendars. Timetable queries then list departures and itineraries for one service day. The planner picks the latest itinerary that still arrives on time and, when one exists, the next later backup. The CLI prints text or JSON. `leave-by serve` returns that same JSON over HTTP on localhost. Calendar mode reads remaining class start times from a local `.ics` file and asks the planner for each one.

Feed lookup order:

1. `--feed` if you pass it
2. `LEAVE_BY_FEED` if that environment variable is set
3. the zip saved by `leave-by fetch`, if it is present
4. the vendored fixture packaged with leave-by

The cache path is `$XDG_CACHE_HOME/leave-by/google_transit.zip`, or `~/.cache/leave-by/google_transit.zip` when `XDG_CACHE_HOME` is unset. `leave-by fetch --output PATH` writes somewhere else. The download goes to a temporary file and replaces the destination only after the file is a zip that contains the expected GTFS tables. If the download fails, the previous snapshot is left alone.

Realtime GTFS-RT updates are not included. That is a follow-up.

## Data source

Schedules come from BART's public GTFS feed:

- Developer page: https://www.bart.gov/schedules/developers/gtfs
- Feed zip: https://www.bart.gov/dev/schedules/google_transit.zip

Use of the feed follows the [BART Developer License Agreement](https://www.bart.gov/schedules/developers/developer-license-agreement). The data is provided as-is, BART can change or withdraw it, and official BART logos and the system map are not used here.

Tests use a vendored snapshot under `tests/fixtures/gtfs/`. The same trimmed feed is packaged with leave-by so the CLI can run offline before you fetch. That fixture is a trimmed copy of the public feed: Downtown Berkeley (DBRK), MacArthur (MCAR), Embarcadero (EMBR), and Richmond (RICH), plus a small set of weekday trips that connect them. The full feed zip is not committed.

The fixture weekday service is active on Monday through Friday from 2026-08-10 through 2027-01-08, except for the holiday removals listed in `calendar_dates.txt`. Monday 2026-12-21 is one known active weekday in that window.

To refresh the snapshot, run `leave-by fetch`. That writes the current public zip into the cache. Pass `--feed tests/fixtures/gtfs` to keep using the vendored fixture instead. Tests always use the fixture and do not download the live feed.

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

CLI snapshot tests compare against golden files in `tests/snapshots/`. They set `NO_COLOR=1` and `TERM=dumb` so the output stays stable in CI. Tests never call the public internet. Fetch tests mock the download, and other tests fail if `urllib` tries to open a non-loopback URL.

## CLI

Normal commands stay offline. Pass `--feed` with a GTFS directory or zip, or set `LEAVE_BY_FEED`. Otherwise the command uses the fetched cache if you have run `leave-by fetch`, then the vendored fixture.

```bash
leave-by --help
leave-by --version

leave-by fetch
leave-by fetch --output ./google_transit.zip

leave-by DBRK RICH --arrive-by 15:20 --date 2026-12-21 --feed tests/fixtures/gtfs
leave-by berkeley richmond --arrive-by 15:20 --date 2026-12-21 --feed tests/fixtures/gtfs --walk-min 8
leave-by 37.8715,-122.2681 RICH --arrive-by 15:20 --date 2026-12-21 --feed tests/fixtures/gtfs
leave-by DBRK RICH --arrive-by 15:20 --date 2026-12-21 --feed tests/fixtures/gtfs --json

leave-by --calendar tests/fixtures/classes.ics --from RICH --to DBRK --date 2026-12-21 --now 14:00 --feed tests/fixtures/gtfs

leave-by serve
leave-by serve --port 8080 --feed tests/fixtures/gtfs
```

`--date` defaults to today. `--walk-min` is the walk to the origin station. `--dest-walk-min` is the walk after leaving the destination station. If the origin is a coordinate and `--walk-min` is omitted, the walk time is estimated from the distance to the nearest station.

In calendar mode, `--from` is the origin and `--to` is the campus stop. `--now HH:MM` sets the clock used to decide which classes are still remaining. If `--now` is omitted, the command uses the current time in America/Los_Angeles. When no classes remain, it prints `No remaining classes on YYYY-MM-DD.` and exits 0.

`leave-by serve` listens on `127.0.0.1` port 8000 by default. `--host` may be `127.0.0.1`, `localhost`, or another loopback address. A public bind such as `0.0.0.0` is refused.

```bash
curl "http://127.0.0.1:8000/health"
curl "http://127.0.0.1:8000/leave-by?origin=DBRK&destination=RICH&arrive_by=15:20&date=2026-12-21"
curl "http://127.0.0.1:8000/calendar?calendar=tests/fixtures/classes.ics&from=RICH&to=DBRK&date=2026-12-21&now=14:00"
```

A text demo of these commands is in [docs/demo.md](docs/demo.md). That file is a placeholder for a recorded GIF; no recording is checked in.

## JSON output

`--json` prints a stable object. Field names should not change casually. Add a new field if the output needs to grow.

Arrive-by JSON always includes `arrive_by`, `backup`, `backup_note`, `date`, `dest_walk_min`, `destination`, `leave_by`, `origin`, `recommended`, and `walk_min`. Station objects include `name`, `query`, and `stop_id`, plus `lat` and `lon` when the feed has coordinates. A coordinate origin also includes `distance_m`. Each itinerary includes `arrival`, `departure`, `destination_arrival`, `leave_by`, `legs`, and `transfers`. A backup itinerary also includes `minutes_late`. Ride legs include `alight`, `arrival`, `board`, `departure`, `headsign`, `route`, `trip_id`, and `type`. Errors are `{"error": "..."}`.

Calendar JSON includes `date`, `dest_walk_min`, `destination`, `events`, `origin`, and `walk_min`. Each event includes `end`, `leave_by`, `plan`, `start`, and `summary`. When no classes remain, the object also includes `message`.

`leave-by serve` returns these same objects.

Sample output for the arrive-by fixture query:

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

Sample output for the calendar fixture query:

```
Remaining classes on 2026-12-21
From: Richmond (RICH)
To: Downtown Berkeley (DBRK)

15:20  CS 61A Lecture
  Leave by 14:51 to arrive by 15:20.

16:10  Physics 7A, Discussion section 12
  Leave by 14:51 to arrive by 16:10.
```

If no itinerary arrives on time, or if a station, time, or feed path is invalid, the command prints a short error and exits with a non-zero status.
