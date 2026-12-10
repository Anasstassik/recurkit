from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import islice

from hypothesis import given, settings
from hypothesis import strategies as st

from recurkit import Calendar, parse_ics
from recurkit.expand import Occurrence
from recurkit.ical import Event, format_calendar

TRICKY = st.text(alphabet=st.sampled_from(list('ab ;,\\\n:\t"é')), min_size=1, max_size=8)
ZONES = ("floating", "utc", "Office", "Europe/Kyiv", "America/New_York")
GAPS = {
    "Europe/Kyiv": datetime(2026, 3, 29, 3, 30),
    "America/New_York": datetime(2026, 3, 8, 2, 30),
}


def _escaped(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _office(offset: int, daylight: bool, names: tuple[str, str]) -> list[str]:
    def hours(value: int) -> str:
        return f"{'+' if value >= 0 else '-'}{abs(value):02d}00"

    lines = ["BEGIN:VTIMEZONE", "TZID:Office", "BEGIN:STANDARD", "DTSTART:20001029T040000"]
    if daylight:
        lines.append("RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU")
    lines += [
        f"TZOFFSETFROM:{hours(offset + daylight)}",
        f"TZOFFSETTO:{hours(offset)}",
        f"TZNAME:{_escaped(names[0])}",
        "END:STANDARD",
    ]
    if daylight:
        lines += [
            "BEGIN:DAYLIGHT",
            "DTSTART:20000326T030000",
            "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU",
            f"TZOFFSETFROM:{hours(offset)}",
            f"TZOFFSETTO:{hours(offset + 1)}",
            f"TZNAME:{_escaped(names[1])}",
            "END:DAYLIGHT",
        ]
    return [*lines, "END:VTIMEZONE"]


def _moment(name: str, zone: str, wall: datetime, params: str = "") -> str:
    text = f"{wall:%Y%m%dT%H%M%S}"
    if zone == "floating":
        return f"{name}{params}:{text}"
    if zone == "utc":
        return f"{name}{params}:{text}Z"
    return f"{name}{params};TZID={zone}:{text}"


@dataclass(frozen=True)
class Intent:
    prodids: list[str]
    uids: list[str]
    summaries: list[str]
    names: list[str]
    text: str


@st.composite
def _event(draw: st.DrawFn, uid: str, summary: str, zones: tuple[str, ...]) -> list[str]:
    zone = draw(st.sampled_from(zones))
    gap = zone in GAPS and draw(st.booleans())
    start = (
        GAPS[zone] if gap else datetime(2026, 3, 20, 9) + timedelta(hours=draw(st.integers(0, 47)))
    )
    lines = [
        "BEGIN:VEVENT",
        f"UID:{_escaped(uid)}",
        f"SUMMARY:{_escaped(summary)}",
        _moment("DTSTART", zone, start),
        draw(
            st.sampled_from(
                [
                    "DURATION:PT45M",
                    "DURATION:P1DT2H",
                    _moment("DTEND", zone, start + timedelta(hours=2)),
                ]
            )
        ),
    ]
    lines += draw(st.sampled_from([[], ["TRANSP:TRANSPARENT"], ["STATUS:TENTATIVE"]]))
    overrides: list[list[str]] = []
    if draw(st.booleans()):
        count = draw(st.integers(3, 8))
        lines.append(f"RRULE:FREQ=DAILY;COUNT={count}")
        excluded = draw(st.sets(st.integers(1, count - 1), max_size=2))
        lines += [_moment("EXDATE", zone, start + timedelta(days=day)) for day in sorted(excluded)]
        if draw(st.booleans()):
            lines.append(_moment("RDATE", zone, start + timedelta(days=count, hours=3)))
        free = [day for day in range(1, count) if day not in excluded]
        for day in draw(st.lists(st.sampled_from(free), max_size=2, unique=True)) if free else []:
            rid = start + timedelta(days=day)
            moved = rid + timedelta(minutes=draw(st.integers(-8, 8)) * 30)
            scope = draw(st.sampled_from(["", ";RANGE=THISANDFUTURE"]))
            body = [
                "BEGIN:VEVENT",
                f"UID:{_escaped(uid)}",
                _moment("RECURRENCE-ID", zone, rid, scope),
                _moment("DTSTART", zone, moved),
                f"SUMMARY:{_escaped(draw(TRICKY))}",
            ]
            body += draw(st.sampled_from([[], ["STATUS:CANCELLED"]]))
            overrides.append([*body, "END:VEVENT"])
    return [*lines, "END:VEVENT", *(line for block in overrides for line in block)]


@st.composite
def calendars(draw: st.DrawFn) -> Intent:
    parts = draw(st.integers(1, 2))
    prodids = [draw(TRICKY) for _ in range(parts)]
    uids = [f"{draw(TRICKY)}#{index}" for index in range(parts * 2)]
    summaries = [draw(TRICKY) for _ in uids]
    names: list[str] = []
    lines: list[str] = []
    for part in range(parts):
        lines += ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{_escaped(prodids[part])}"]
        zones = tuple(zone for zone in ZONES if zone != "Office")
        if draw(st.booleans()):
            pair = (draw(TRICKY), draw(TRICKY))
            daylight = draw(st.booleans())
            names += [pair[0], pair[1]] if daylight else [pair[0]]
            lines += _office(draw(st.integers(-5, 5)), daylight, pair)
            zones = ZONES
        for index in (2 * part, 2 * part + 1):
            lines += draw(_event(uids[index], summaries[index], zones))
        lines.append("END:VCALENDAR")
    return Intent(prodids, uids, summaries, names, "\n".join(lines) + "\n")


def _moments(values: list[Occurrence]) -> list[tuple[object, ...]]:
    return [(value, getattr(value, "utcoffset", lambda: None)(), f"{value}") for value in values]


def _event_key(event: Event) -> tuple[object, ...]:
    starts = list(islice(event.starts(), 10))
    return (
        event.uid,
        event.summary,
        event.tzid,
        event.transparency,
        event.status,
        event.recurrence_id,
        event.this_and_future,
        _moments([event.start, event.end, *event.rdates, *sorted(event.exdates)]),
        _moments(starts),
        _moments([event.end_for(start) for start in starts]),
        [_event_key(override) for override in event.overrides],
    )


def _key(calendar: Calendar) -> tuple[object, ...]:
    zones = [
        (
            zone.tzid,
            [
                (o.kind, o.start, o.offset_from, o.offset_to, o.name, o.rule, o.rdates)
                for o in zone.observances
            ],
        )
        for zone in calendar.timezones
    ]
    return calendar.prodids, zones, [_event_key(event) for event in calendar]


@settings(deadline=None)
@given(intent=calendars())
def test_pp7_a_calendar_reads_back_the_same_and_writes_the_same_text(intent: Intent) -> None:
    calendar = parse_ics(intent.text)
    assert list(calendar.prodids) == intent.prodids
    assert [event.uid for event in calendar] == intent.uids
    assert [event.summary for event in calendar] == intent.summaries
    names = [o.name for zone in calendar.timezones for o in zone.observances]
    assert sorted(name or "" for name in names) == sorted(intent.names)
    written = format_calendar(calendar)
    again = parse_ics(written)
    assert _key(again) == _key(calendar)
    assert format_calendar(again) == written


@settings(deadline=None)
@given(intent=calendars())
def test_pp7_the_events_of_each_calendar_read_back_without_their_calendar(intent: Intent) -> None:
    calendar = parse_ics(intent.text)
    for part in calendar.parts or (calendar,):
        again = parse_ics(format_calendar(list(part)))
        assert [_event_key(event) for event in again] == [_event_key(event) for event in part]
