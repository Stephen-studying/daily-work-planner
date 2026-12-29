#!/usr/bin/env python3
"""Create a simple ICS calendar event without external dependencies."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass
class CalendarEvent:
    title: str
    start: datetime
    end: datetime
    description: str = ""
    alarm_minutes: int | None = None


def resolve_timezone(value: str) -> tzinfo | None:
    if value == "floating":
        return None
    if value == "local":
        return datetime.now().astimezone().tzinfo
    if value.upper() in {"UTC", "ETC/UTC", "Z"}:
        return timezone.utc
    try:
        return ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown IANA timezone: {value}. Install the 'calendar' extra for bundled tzdata.") from exc


def parse_local(value: str, timezone_name: str = "local") -> datetime:
    parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M")
    zone = resolve_timezone(timezone_name)
    return parsed.replace(tzinfo=zone) if zone is not None else parsed


def ics_datetime(value: datetime) -> str:
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return value.strftime("%Y%m%dT%H%M%S")


def escape_ics(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def alarm_block(minutes_before: int | None) -> list[str]:
    if minutes_before is None:
        return []
    return [
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        f"DESCRIPTION:Reminder: {minutes_before} minutes before",
        f"TRIGGER:-PT{minutes_before}M",
        "END:VALARM",
    ]


def event_lines(event: CalendarEvent, now: str) -> list[str]:
    uid = f"{uuid4()}@daily-work-planner"
    lines = [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{now}",
        f"DTSTART:{ics_datetime(event.start)}",
        f"DTEND:{ics_datetime(event.end)}",
        f"SUMMARY:{escape_ics(event.title)}",
        f"DESCRIPTION:{escape_ics(event.description)}",
    ]
    lines.extend(alarm_block(event.alarm_minutes))
    lines.append("END:VEVENT")
    return lines


def build_calendar(events: list[CalendarEvent]) -> str:
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Daily Work Planner//EN", "CALSCALE:GREGORIAN"]
    for event in events:
        lines.extend(event_lines(event, now))
    lines.extend(["END:VCALENDAR", ""])
    return "\r\n".join(lines)


def build_ics(
    title: str,
    start: datetime,
    end: datetime,
    description: str,
    alarm_minutes: int | None = None,
) -> str:
    return build_calendar([CalendarEvent(title, start, end, description, alarm_minutes)])


def write_calendar(path: Path, content: str) -> None:
    # build_calendar already emits RFC 5545 CRLF. Avoid OS newline translation.
    path.write_bytes(content.encode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a simple .ics event.")
    parser.add_argument("--title", required=True)
    parser.add_argument("--start", required=True, help="Local start time: YYYY-MM-DDTHH:MM")
    parser.add_argument("--end", required=True, help="Local end time: YYYY-MM-DDTHH:MM")
    parser.add_argument("--description", default="")
    parser.add_argument("--alarm-minutes", type=int, help="Add a display reminder before the event.")
    parser.add_argument("--timezone", default="local", help="IANA timezone, 'local', or 'floating'.")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    start = parse_local(args.start, args.timezone)
    end = parse_local(args.end, args.timezone)
    content = build_ics(args.title, start, end, args.description, args.alarm_minutes)
    write_calendar(Path(args.output), content)
    print(args.output)


if __name__ == "__main__":
    main()
