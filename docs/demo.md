# Demo

This page is a placeholder for a recorded demo GIF. No recording is checked in yet.

Until a GIF exists, the commands below show real output from the vendored fixture.

## Arrive-by query

```bash
leave-by DBRK RICH --arrive-by 15:20 --date 2026-12-21 --feed tests/fixtures/gtfs
```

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

## Coordinate origin

```bash
leave-by 37.8715,-122.2681 RICH --arrive-by 15:20 --date 2026-12-21 --feed tests/fixtures/gtfs
```

```
Leave by 15:01 to reach Richmond by 15:20.
Date: 2026-12-21
From: Downtown Berkeley (DBRK)
To: Richmond (RICH)

Recommended itinerary
  15:01  Walk 2 min (155 m) to Downtown Berkeley
  15:03  Depart Downtown Berkeley on Orange-N toward Richmond
  15:17  Arrive Richmond
  Arrive at destination 15:17

Backup if you miss this train
  15:10  Walk 2 min (155 m) to Downtown Berkeley
  15:12  Depart Downtown Berkeley on Red-N toward Richmond
  15:25  Arrive Richmond
  Arrive at destination 15:25 (5 min after 15:20)
```

## Calendar mode

```bash
leave-by --calendar tests/fixtures/classes.ics --from RICH --to DBRK --date 2026-12-21 --now 14:00 --feed tests/fixtures/gtfs
```

```
Remaining classes on 2026-12-21
From: Richmond (RICH)
To: Downtown Berkeley (DBRK)

15:20  CS 61A Lecture
  Leave by 14:51 to arrive by 15:20.

16:10  Physics 7A, Discussion section 12
  Leave by 14:51 to arrive by 16:10.
```

## Local JSON API

```bash
leave-by serve --feed tests/fixtures/gtfs
curl "http://127.0.0.1:8000/leave-by?origin=DBRK&destination=RICH&arrive_by=15:20&date=2026-12-21"
```

The JSON body uses the same field names as `leave-by --json`. For that fixture query, `leave_by` is `15:03:00`.
