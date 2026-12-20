# leave-by

leave-by is a CLI that answers questions like "What's the latest I can leave to get to campus by 3:10?" using a public BART GTFS snapshot. It is meant to run fully offline in tests, with no API key.

The real query commands are not in this milestone yet. For now the `leave-by` command supports `--help` and `--version`. A later milestone will add `leave-by fetch` to download a current zip.

The package can load a GTFS directory or zip with a small standard-library parser. It reads `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`, `calendar.txt`, and optional `calendar_dates.txt`. Stop lookup accepts a station abbreviation such as `DBRK` or a partial station name such as `berkeley`, and it prefers parent stations over platform stops.

Timetable helpers live in `leaveby.queries`. `active_service_ids` applies the weekly calendar and `calendar_dates.txt` exceptions. `departures_from` lists trains leaving a station, including its platform stops, after a service-day time. `itineraries_arriving_by` finds direct trips and one-transfer trips that reach a destination by a given time. Query times are seconds since the start of the service day, so values at or after `24:00:00` stay on that same day.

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

## CLI

```bash
leave-by --help
leave-by --version
```
