from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime

from recurkit.errors import RuleValidationError
from recurkit.expand import Occurrence
from recurkit.ical.calendar import Calendar
from recurkit.ical.contentline import CONTROL, NOT_PARAMTEXT, TEXT_PROPERTIES
from recurkit.ical.event import Event, Transparency
from recurkit.ical.values import Duration, format_duration
from recurkit.ical.vtimezone import Observance, VTimezone, format_utc_offset
from recurkit.ical.vtimezone_provider import VTimezoneProvider
from recurkit.recurrence_set import RecurrenceSet
from recurkit.rule.model import format_date_value
from recurkit.timezones import TimeZoneProvider

LINE_OCTETS = 75
PRODID = "-//RecurKit//RecurKit//EN"
_QUOTE_IF = frozenset(';:,"')


def fold(line: str, width: int = LINE_OCTETS) -> str:
    pieces: list[str] = []
    current: list[str] = []
    size, limit = 0, width
    for char in line:
        octets = len(char.encode("utf-8"))
        if size + octets > limit:
            pieces.append("".join(current))
            current, size, limit = [], 0, width - 1
        current.append(char)
        size += octets
    pieces.append("".join(current))
    return "\r\n ".join(pieces)


def _param_value(value: str) -> str:
    if '"' in value:
        raise RuleValidationError(
            "ICAL-02", f"a parameter value cannot contain a double quote: {value!r}"
        )
    return f'"{value}"' if _QUOTE_IF & set(value) else value


def format_content_line(name: str, value: str, params: Mapping[str, str] | None = None) -> str:
    zone = (params or {}).get("TZID")
    if zone is not None and NOT_PARAMTEXT.search(zone):
        raise RuleValidationError("ICAL-10", f"TZID {zone!r} cannot be written as a parameter")
    head = name.upper() + "".join(
        f";{key.upper()}={_param_value(param)}" for key, param in (params or {}).items()
    )
    return f"{head}:{value}"


def _date_line(name: str, values: Iterable[Occurrence], params: dict[str, str]) -> str:
    text = ",".join(format_date_value(value) for value in values)
    return format_content_line(name, text, params)


def _date_lines(
    name: str,
    values: Iterable[Occurrence],
    provider: TimeZoneProvider | None,
    tzid: str | None,
) -> list[str]:
    ordered = sorted(values)
    if not ordered:
        return []
    first = ordered[0]
    if not isinstance(first, datetime):
        return [_date_line(name, ordered, {"VALUE": "DATE"})]
    if provider is None or tzid is None:
        return [_date_line(name, ordered, {})]
    local: list[datetime] = []
    utc: list[datetime] = []
    for value in ordered:
        assert isinstance(value, datetime)
        wall = provider.to_local(tzid, value)
        if provider.localize(tzid, wall) == value:
            local.append(wall)
        else:
            utc.append(value.astimezone(UTC))
    lines = [_date_line(name, local, {"TZID": tzid})] if local else []
    return lines + ([_date_line(name, utc, {})] if utc else [])


def _dtstart_line(rset: RecurrenceSet) -> str:
    start: date | datetime = rset.rule.require_dtstart()
    if not isinstance(start, datetime):
        return format_content_line("DTSTART", format_date_value(start), {"VALUE": "DATE"})
    params = {"TZID": rset.tzid} if rset.tzid is not None else {}
    return format_content_line("DTSTART", format_date_value(start), params)


def _recurrence_lines(rset: RecurrenceSet) -> list[str]:
    lines = [_dtstart_line(rset), format_content_line("RRULE", rset.rule.to_text())]
    lines += _date_lines("RDATE", rset.rdates, rset.provider, rset.tzid)
    return lines + _date_lines("EXDATE", rset.exdates, rset.provider, rset.tzid)


def format_recurrence(rset: RecurrenceSet) -> str:
    return _join(_recurrence_lines(rset))


def _join(lines: Iterable[str]) -> str:
    return "".join(fold(line) + "\r\n" for line in lines)


def escape_text(value: str) -> str:
    lines = value.replace("\r\n", "\n").replace("\r", "\n")
    found = CONTROL.search(lines.replace("\n", ""))
    if found is not None:
        raise RuleValidationError("ICAL-10", f"TEXT cannot contain {found.group()!r}")
    return lines.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def format_text_line(name: str, value: str) -> str:
    if name.upper() not in TEXT_PROPERTIES:
        raise ValueError(f"{name} is not a TEXT property")
    return format_content_line(name, escape_text(value))


def _moment_line(
    name: str, event: Event, value: Occurrence, params: Mapping[str, str] | None = None
) -> str:
    extra = dict(params or {})
    if not isinstance(value, datetime):
        return format_content_line(name, format_date_value(value), {"VALUE": "DATE", **extra})
    if event.tzid is None or event.provider is None or value.tzinfo is None:
        return format_content_line(name, format_date_value(value), extra)
    wall = event.provider.to_local(event.tzid, value)
    if event.provider.localize(event.tzid, wall) != value:
        return format_content_line(name, format_date_value(value.astimezone(UTC)), extra)
    return format_content_line(name, format_date_value(wall), {"TZID": event.tzid, **extra})


def format_event(event: Event) -> list[str]:
    lines = ["BEGIN:VEVENT", format_text_line("UID", event.uid)]
    if event.summary:
        lines.append(format_text_line("SUMMARY", event.summary))
    if event.recurrence_id is not None:
        scope = {"RANGE": "THISANDFUTURE"} if event.this_and_future else None
        lines.append(_moment_line("RECURRENCE-ID", event, event.recurrence_id, scope))
    if event.recurrence is None:
        lines.append(_moment_line("DTSTART", event, event.start))
        lines += _date_lines("RDATE", event.rdates, event.provider, event.tzid)
        lines += _date_lines("EXDATE", event.exdates, event.provider, event.tzid)
    else:
        lines += _recurrence_lines(event.recurrence)
    if isinstance(event.length, Duration):
        if event.length != Duration() or event.all_day:
            lines.append(format_content_line("DURATION", format_duration(event.length)))
    elif event.length:
        lines.append(_moment_line("DTEND", event, event.end))
    if event.transparency is not Transparency.OPAQUE:
        lines.append(format_content_line("TRANSP", event.transparency.value))
    if event.status is not None:
        lines.append(format_content_line("STATUS", event.status.value))
    return [*lines, "END:VEVENT"]


def _observance_rule(observance: Observance) -> str:
    rule = observance.rule
    assert rule is not None
    text = rule.to_text()
    if not isinstance(rule.until, datetime):
        return text
    utc = (rule.until - observance.offset_from).replace(tzinfo=UTC)
    local = f"UNTIL={format_date_value(rule.until)}"
    return text.replace(local, f"UNTIL={format_date_value(utc)}")


def format_observance(observance: Observance) -> list[str]:
    kind = observance.kind.value
    lines = [f"BEGIN:{kind}", format_content_line("DTSTART", format_date_value(observance.start))]
    if observance.rule is not None:
        lines.append(format_content_line("RRULE", _observance_rule(observance)))
    if observance.rdates:
        lines.append(_date_line("RDATE", observance.rdates, {}))
    lines.append(format_content_line("TZOFFSETFROM", format_utc_offset(observance.offset_from)))
    lines.append(format_content_line("TZOFFSETTO", format_utc_offset(observance.offset_to)))
    if observance.name is not None:
        lines.append(format_text_line("TZNAME", observance.name))
    return [*lines, f"END:{kind}"]


def format_vtimezone(zone: VTimezone) -> list[str]:
    lines = ["BEGIN:VTIMEZONE", format_text_line("TZID", zone.tzid)]
    for observance in zone.observances:
        lines += format_observance(observance)
    return [*lines, "END:VTIMEZONE"]


def _zones_of(events: Iterable[Event], known: list[VTimezone]) -> list[VTimezone]:
    found = {zone.tzid: zone for zone in known}
    added: list[VTimezone] = []
    for event in events:
        provider = event.provider
        if event.tzid is None or not isinstance(provider, VTimezoneProvider):
            continue
        zone = provider.timezone(event.tzid)
        if zone is None:
            continue
        seen = found.setdefault(zone.tzid, zone)
        if seen is zone:
            if zone not in added and zone not in known:
                added.append(zone)
        elif format_vtimezone(seen) != format_vtimezone(zone):
            raise RuleValidationError(
                "TZC-01", f"two different VTIMEZONEs with TZID {zone.tzid} cannot share a VCALENDAR"
            )
    return added


def format_calendar(calendar: Calendar | Iterable[Event], prodid: str = PRODID) -> str:
    if isinstance(calendar, Calendar) and calendar.parts:
        return "".join(format_calendar(part) for part in calendar.parts)
    if isinstance(calendar, Calendar) and calendar.prodids:
        prodid = calendar.prodids[0]
    events = list(calendar)
    every = [item for event in events for item in (event, *event.overrides)]
    zones = list(calendar.timezones) if isinstance(calendar, Calendar) else []
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", format_text_line("PRODID", prodid)]
    for zone in [*zones, *_zones_of(every, zones)]:
        lines += format_vtimezone(zone)
    for event in every:
        lines += format_event(event)
    return _join([*lines, "END:VCALENDAR"])
