from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import Enum

from recurkit import calendar_math as cm
from recurkit.errors import ICalParseError, RecurKitError, RuleValidationError, TimeZoneError
from recurkit.ical.components import Component
from recurkit.ical.contentline import ContentLine, check_zone_id, split_values
from recurkit.ical.recurrence import parse_date_value
from recurkit.rule import Rule, parse_rrule, validate
from recurkit.timezones.posix import PosixDate, PosixZone

_UTC_OFFSET = re.compile(r"([+-])(\d\d)(\d\d)(\d\d)?", re.ASCII)
_DAY = timedelta(days=1)
_COMMON_YEAR = 2001


class ObservanceKind(Enum):
    STANDARD = "STANDARD"
    DAYLIGHT = "DAYLIGHT"


@dataclass(frozen=True)
class Observance:
    kind: ObservanceKind
    start: datetime
    offset_from: timedelta
    offset_to: timedelta
    rule: Rule | None = None
    rdates: tuple[datetime, ...] = ()
    name: str | None = None
    line: int = 0

    def __post_init__(self) -> None:
        if self.start.tzinfo is not None:
            raise RuleValidationError(
                "TZC-03", f"line {self.line}: observance DTSTART must be a local DATE-TIME"
            )
        format_utc_offset(self.offset_from)
        format_utc_offset(self.offset_to)


@dataclass(frozen=True)
class VTimezone:
    tzid: str
    observances: tuple[Observance, ...]
    line: int = 0

    def __post_init__(self) -> None:
        if not self.tzid.strip():
            raise RuleValidationError("TZC-01", f"VTIMEZONE on line {self.line} has an empty TZID")
        if not self.observances:
            raise RuleValidationError(
                "TZC-02", f"VTIMEZONE {self.tzid} on line {self.line} has no STANDARD or DAYLIGHT"
            )


def parse_utc_offset(text: str, line: int | None = None) -> timedelta:
    match = _UTC_OFFSET.fullmatch(text.strip(" "))
    if match is None:
        raise RuleValidationError("TZC-04", f"line {line}: {text!r} is not a UTC-OFFSET value")
    sign, hours, minutes, seconds = match.groups()
    if int(hours) > 23 or int(minutes) > 59 or int(seconds or 0) > 59:
        raise RuleValidationError(
            "TZC-04", f"line {line}: {text!r} has hours over 23 or minutes or seconds over 59"
        )
    if sign == "-" and not int(hours + minutes + (seconds or "0")):
        raise RuleValidationError("TZC-04", f"line {line}: {text!r} must be written as +0000")
    size = timedelta(hours=int(hours), minutes=int(minutes), seconds=int(seconds or 0))
    return -size if sign == "-" else size


def format_utc_offset(offset: timedelta) -> str:
    seconds = int(offset.total_seconds())
    if offset % timedelta(seconds=1) or abs(seconds) >= 24 * 3600:
        raise RuleValidationError("TZC-04", f"{offset!r} is not a UTC-OFFSET value")
    hours, rest = divmod(abs(seconds), 3600)
    minutes, second = divmod(rest, 60)
    text = f"{'-' if seconds < 0 else '+'}{hours:02d}{minutes:02d}"
    return text + (f"{second:02d}" if second else "")


def _local(line: ContentLine, text: str) -> datetime:
    value = parse_date_value(text, line)
    if not isinstance(value.value, datetime) or value.value.tzinfo or value.tzid:
        raise RuleValidationError(
            "TZC-03", f"{line.name} on line {line.line} must be a local DATE-TIME"
        )
    return value.value


def _rule(line: ContentLine, start: datetime, offset_from: timedelta) -> Rule:
    with line.located():
        parts = parse_rrule(line.value, dtstart=start)
        until = parts.until
        if isinstance(until, datetime) and until.tzinfo is not None:
            parts = replace(parts, until=(until + offset_from).replace(tzinfo=None))
        return validate(parts)


def _offset(component: Component, name: str) -> timedelta:
    found = component.first(name)
    if found is None:
        raise RuleValidationError(
            "TZC-03", f"{component.name} on line {component.line} has no {name}"
        )
    return parse_utc_offset(found.value, found.line)


def _observance(component: Component) -> Observance:
    dtstart = component.required("DTSTART")
    start = _local(dtstart, dtstart.value)
    offset_from = _offset(component, "TZOFFSETFROM")
    offset_to = _offset(component, "TZOFFSETTO")
    rrule = component.first("RRULE")
    name = component.all("TZNAME")
    return Observance(
        kind=ObservanceKind(component.name),
        start=start,
        offset_from=offset_from,
        offset_to=offset_to,
        rule=None if rrule is None else _rule(rrule, start, offset_from),
        rdates=tuple(
            sorted(
                _local(rd, text) for rd in component.all("RDATE") for text in split_values(rd.value)
            )
        ),
        name=name[0].text() if name else None,
        line=component.line,
    )


def parse_vtimezone(component: Component) -> VTimezone:
    tzid_line = component.required("TZID")
    tzid = tzid_line.text().strip()
    check_zone_id(tzid, tzid_line.line)
    if not tzid:
        raise RuleValidationError("TZC-01", f"VTIMEZONE on line {component.line} has an empty TZID")
    observances = [c for c in component.children if c.name in ("STANDARD", "DAYLIGHT")]
    if not observances:
        raise RuleValidationError(
            "TZC-02", f"VTIMEZONE {tzid} on line {component.line} has no STANDARD or DAYLIGHT"
        )
    try:
        parsed = tuple(_observance(child) for child in observances)
    except RecurKitError as exc:
        exc.add_note(f"in VTIMEZONE {tzid} on line {component.line}")
        raise
    return VTimezone(tzid, tuple(sorted(parsed, key=lambda o: o.start)), component.line)


def parse_vtimezones(calendar: Component) -> tuple[VTimezone, ...]:
    zones: dict[str, VTimezone] = {}
    for child in calendar.components("VTIMEZONE"):
        zone = parse_vtimezone(child)
        if zone.tzid in zones:
            raise ICalParseError(f"two VTIMEZONEs share TZID {zone.tzid}", line=zone.line)
        zones[zone.tzid] = zone
    return tuple(zones.values())


def _posix_rule(when: PosixDate, start: datetime, tzid: str) -> Rule:
    text = when.text
    if text.startswith("M"):
        month, week, weekday = (int(part) for part in text[1:].split("."))
        code = cm.Weekday((weekday - 1) % cm.DAYS_IN_WEEK).code
        by = f"BYMONTH={month};BYDAY={-1 if week == 5 else week}{code}"
    elif text.startswith("J"):
        day = date(_COMMON_YEAR, 1, 1) + (int(text[1:]) - 1) * _DAY
        by = f"BYMONTH={day.month};BYMONTHDAY={day.day}"
    else:
        by = f"BYYEARDAY={int(text) + 1}"
    try:
        return Rule.parse(f"FREQ=YEARLY;{by}", dtstart=start)
    except RecurKitError as exc:
        raise TimeZoneError(f"cannot write the POSIX date {text!r} as a rule", tzid=tzid) from exc


def _onset(zone: PosixZone, when: PosixDate, at: timedelta, year: int) -> datetime:
    if not timedelta(0) <= at < _DAY:
        raise TimeZoneError("a switch time outside 0-24 h has no VTIMEZONE form", tzid=zone.name)
    return datetime.combine(when.in_year(year), datetime.min.time()) + at


def vtimezone_from_posix(zone: PosixZone, since: int = 1970) -> VTimezone:
    standard, daylight = zone.standard, zone.daylight
    if daylight is None or zone.start is None or zone.end is None:
        only = Observance(ObservanceKind.STANDARD, datetime(since, 1, 1), standard, standard)
        return VTimezone(zone.name, (only,))
    begin = _onset(zone, zone.start, zone.start_time, since)
    finish = _onset(zone, zone.end, zone.end_time, since)
    summer = Observance(
        ObservanceKind.DAYLIGHT,
        begin,
        standard,
        daylight,
        _posix_rule(zone.start, begin, zone.name),
    )
    winter = Observance(
        ObservanceKind.STANDARD,
        finish,
        daylight,
        standard,
        _posix_rule(zone.end, finish, zone.name),
    )
    return VTimezone(zone.name, tuple(sorted((summer, winter), key=lambda o: o.start)))
