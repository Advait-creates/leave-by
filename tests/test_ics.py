"""Tests for the small iCalendar parser."""

from datetime import date, datetime
from pathlib import Path

from leaveby.ics import (
    LOCAL_TZ,
    combine_day_and_clock,
    event_clock_seconds,
    load_calendar,
    parse_calendar,
    remaining_events,
)

FIXTURE = Path(__file__).parent / "fixtures" / "classes.ics"
DAY = date(2026, 12, 21)


def test_fixture_parses_timed_all_day_utc_and_floating_events() -> None:
    events = load_calendar(FIXTURE)
    by_summary = {event.summary: event for event in events}

    reading = by_summary["Campus reading day"]
    assert reading.all_day is True
    assert reading.start == DAY

    math = by_summary["Math 1A"]
    assert math.all_day is False
    assert math.start_local is not None
    assert math.start_local.tzinfo is not None
    assert math.start_local.astimezone(LOCAL_TZ).hour == 9
    assert math.start_local.astimezone(LOCAL_TZ).minute == 10

    lecture = by_summary["CS 61A Lecture"]
    assert lecture.start_local is not None
    local = lecture.start_local.astimezone(LOCAL_TZ)
    assert local == datetime(2026, 12, 21, 15, 20, tzinfo=LOCAL_TZ)
    assert event_clock_seconds(lecture) == 15 * 3600 + 20 * 60

    discussion = by_summary["Physics 7A, Discussion section 12"]
    assert discussion.start_local is not None
    floating = discussion.start_local.astimezone(LOCAL_TZ)
    assert floating.hour == 16
    assert floating.minute == 10


def test_folded_lines_and_escaped_commas() -> None:
    text = (
        "BEGIN:VCALENDAR\n"
        "BEGIN:VEVENT\n"
        "DTSTART;TZID=America/Los_Angeles:20261221T141000\n"
        "SUMMARY:Data 8\\, Lab\n"
        "  section 3\n"
        "END:VEVENT\n"
        "END:VCALENDAR\n"
    )
    events = parse_calendar(text)
    assert len(events) == 1
    assert events[0].summary == "Data 8, Lab section 3"


def test_all_day_events_are_not_remaining() -> None:
    events = load_calendar(FIXTURE)
    now = combine_day_and_clock(DAY, datetime.strptime("08:00", "%H:%M").time())
    remaining = remaining_events(events, DAY, now)
    summaries = [event.summary for event in remaining]
    assert "Campus reading day" not in summaries
    assert summaries == [
        "Math 1A",
        "CS 61A Lecture",
        "Physics 7A, Discussion section 12",
    ]


def test_remaining_skips_classes_that_already_started() -> None:
    events = load_calendar(FIXTURE)
    now = combine_day_and_clock(DAY, datetime.strptime("15:30", "%H:%M").time())
    remaining = remaining_events(events, DAY, now)
    assert [event.summary for event in remaining] == [
        "Physics 7A, Discussion section 12"
    ]
