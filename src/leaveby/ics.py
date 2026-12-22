"""Parse a small subset of iCalendar files with the standard library."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Floating times and "today" in this project are Berkeley local time.
LOCAL_TZ = ZoneInfo("America/Los_Angeles")


class IcsError(Exception):
    """Raised when a calendar file cannot be read or parsed."""


@dataclass(frozen=True)
class CalendarEvent:
    """One VEVENT after timezone conversion to America/Los_Angeles."""

    summary: str
    start: datetime | date
    end: datetime | date | None
    all_day: bool

    @property
    def start_local(self) -> datetime | None:
        """Return the start as an aware local datetime, or None if all-day."""
        if self.all_day or not isinstance(self.start, datetime):
            return None
        return self.start


def load_calendar(path: str | Path) -> list[CalendarEvent]:
    """Read an .ics file and return its VEVENT rows."""
    source = Path(path)
    if not source.is_file():
        raise IcsError(f"Calendar file not found: {source}")
    try:
        text = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise IcsError(f"Could not read calendar file: {source}") from exc
    return parse_calendar(text)


def parse_calendar(text: str) -> list[CalendarEvent]:
    """Parse VEVENT blocks from iCalendar text."""
    events: list[CalendarEvent] = []
    current: dict[str, tuple[dict[str, str], str]] | None = None

    for raw_line in _unfold_lines(text):
        line = raw_line.strip()
        if not line:
            continue
        if line == "BEGIN:VEVENT":
            current = {}
            continue
        if line == "END:VEVENT":
            if current is not None:
                events.append(_event_from_props(current))
            current = None
            continue
        if current is None:
            continue
        name, params, value = _parse_content_line(line)
        current[name] = (params, value)

    return events


def remaining_events(
    events: list[CalendarEvent],
    day: date,
    now: datetime,
) -> list[CalendarEvent]:
    """Return timed events on day that start after now, soonest first.

    All-day events are dropped. now should be timezone-aware.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    cutoff = now.astimezone(LOCAL_TZ)
    remaining: list[CalendarEvent] = []
    for event in events:
        start = event.start_local
        if start is None:
            continue
        local_start = start.astimezone(LOCAL_TZ)
        if local_start.date() != day:
            continue
        if local_start <= cutoff:
            continue
        remaining.append(event)
    remaining.sort(
        key=lambda item: item.start_local
        or datetime.min.replace(tzinfo=LOCAL_TZ)
    )
    return remaining


def event_clock_seconds(event: CalendarEvent) -> int:
    """Return the local start time as seconds since midnight."""
    start = event.start_local
    if start is None:
        raise ValueError("All-day events do not have a clock time")
    local = start.astimezone(LOCAL_TZ)
    return local.hour * 3600 + local.minute * 60 + local.second


def _unfold_lines(text: str) -> list[str]:
    """Join folded iCalendar lines. Continuations start with space or tab."""
    unfolded: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += raw[1:]
        else:
            unfolded.append(raw)
    return unfolded


def _parse_content_line(line: str) -> tuple[str, dict[str, str], str]:
    """Split NAME;PARAM=VALUE:property value into its parts."""
    in_quotes = False
    split_at = None
    for index, char in enumerate(line):
        if char == '"':
            in_quotes = not in_quotes
        elif char == ":" and not in_quotes:
            split_at = index
            break
    if split_at is None:
        raise IcsError(f"Invalid calendar line: {line!r}")

    left = line[:split_at]
    value = line[split_at + 1 :]
    parts = left.split(";")
    name = parts[0].upper()
    params: dict[str, str] = {}
    for item in parts[1:]:
        if "=" not in item:
            continue
        key, raw_value = item.split("=", 1)
        params[key.upper()] = raw_value.strip('"')
    return name, params, value


def _event_from_props(
    props: dict[str, tuple[dict[str, str], str]],
) -> CalendarEvent:
    if "DTSTART" not in props:
        raise IcsError("VEVENT is missing DTSTART")

    start_params, start_value = props["DTSTART"]
    start, all_day = _parse_ics_datetime(start_value, start_params)

    end: datetime | date | None = None
    if "DTEND" in props:
        end_params, end_value = props["DTEND"]
        end, end_all_day = _parse_ics_datetime(end_value, end_params)
        if end_all_day != all_day:
            raise IcsError("DTSTART and DTEND must both be dates or both be times")

    summary = "Untitled event"
    if "SUMMARY" in props:
        summary = _unescape_text(props["SUMMARY"][1]) or summary

    return CalendarEvent(
        summary=summary,
        start=start,
        end=end,
        all_day=all_day,
    )


def _parse_ics_datetime(
    value: str, params: dict[str, str]
) -> tuple[datetime | date, bool]:
    text = value.strip()
    value_type = params.get("VALUE", "").upper()
    if value_type == "DATE" or (len(text) == 8 and text.isdigit()):
        try:
            day = datetime.strptime(text, "%Y%m%d").date()
        except ValueError as exc:
            raise IcsError(f"Invalid DATE value {value!r}") from exc
        return day, True

    utc = text.endswith("Z")
    stamp = text[:-1] if utc else text
    try:
        naive = datetime.strptime(stamp, "%Y%m%dT%H%M%S")
    except ValueError:
        try:
            naive = datetime.strptime(stamp, "%Y%m%dT%H%M")
        except ValueError as exc:
            raise IcsError(f"Invalid DATE-TIME value {value!r}") from exc

    if utc:
        aware = naive.replace(tzinfo=UTC).astimezone(LOCAL_TZ)
        return aware, False

    tzid = params.get("TZID")
    zone = LOCAL_TZ if not tzid else _zone_for(tzid)
    aware = naive.replace(tzinfo=zone).astimezone(LOCAL_TZ)
    return aware, False


def _zone_for(tzid: str) -> ZoneInfo:
    try:
        return ZoneInfo(tzid)
    except ZoneInfoNotFoundError as exc:
        raise IcsError(f"Unknown timezone {tzid!r}") from exc


def _unescape_text(value: str) -> str:
    """Undo iCalendar TEXT escapes such as \\, and \\n."""
    chars: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value):
            nxt = value[index + 1]
            if nxt in {"n", "N"}:
                chars.append("\n")
            else:
                chars.append(nxt)
            index += 2
            continue
        chars.append(char)
        index += 1
    return "".join(chars)


def combine_day_and_clock(day: date, clock: time) -> datetime:
    """Build an aware local datetime from a date and a clock time."""
    return datetime(
        day.year,
        day.month,
        day.day,
        clock.hour,
        clock.minute,
        clock.second,
        tzinfo=LOCAL_TZ,
    )
