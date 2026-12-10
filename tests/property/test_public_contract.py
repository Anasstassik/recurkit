from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import islice

from hypothesis import HealthCheck, assume, example, given, settings
from hypothesis import strategies as st

from recurkit import RecurKitError, RecurrenceSet, Rule, parse_ics
from recurkit.expand import Occurrence, count_expanded_periods
from recurkit.rule import Frequency, RuleParts, validate
from tests.strategies import rules

KINDS = ("all-day", "floating", "utc", "zoned")
ZONE = "Europe/Kyiv"
_DAYS = {
    Frequency.DAILY: 1,
    Frequency.WEEKLY: 7,
    Frequency.MONTHLY: 28,
    Frequency.YEARLY: 365,
}
_SECONDS = {Frequency.HOURLY: 3600, Frequency.MINUTELY: 60, Frequency.SECONDLY: 1}
_BASE = 400
_NO_VALUE = 400_000

years = st.one_of(st.integers(1, 2), st.integers(1970, 2050), st.integers(9998, 9999))
moments = st.builds(
    lambda year, day, second: datetime(year, 1, 1) + timedelta(days=day, seconds=second),
    years,
    st.integers(0, 364),
    st.integers(0, 86399),
)


def _of_kind(kind: str, value: datetime) -> Occurrence:
    if kind == "all-day":
        return value.date()
    if kind == "utc":
        return value.replace(tzinfo=UTC)
    return value


def _until(kind: str, value: datetime) -> Occurrence:
    return value.replace(tzinfo=UTC) if kind == "zoned" else _of_kind(kind, value)


def _days_between(a: Occurrence, b: Occurrence) -> float:
    def ordinal(value: Occurrence) -> float:
        if isinstance(value, datetime):
            return (
                value.toordinal() + (value.hour * 3600 + value.minute * 60 + value.second) / 86400
            )
        return float(value.toordinal())

    return abs(ordinal(a) - ordinal(b))


def _periods_between(rule: Rule, a: Occurrence, b: Occurrence) -> float:
    days = _days_between(a, b)
    if rule.freq in _SECONDS:
        return days + days * 86400 / (_SECONDS[rule.freq] * rule.interval)
    return days / (_DAYS[rule.freq] * rule.interval)


def _budget(rule: Rule, origin: Occurrence, result: Occurrence | None) -> float:
    if result is None:
        return _NO_VALUE
    return _BASE + 4 * _periods_between(rule, origin, result)


@st.composite
def cases(draw: st.DrawFn) -> tuple[Rule, str, Occurrence]:
    kind = draw(st.sampled_from(KINDS))
    parts: RuleParts = draw(rules)
    start = draw(moments)
    if kind == "all-day":
        assume_freq = draw(st.sampled_from(list(_DAYS)))
        parts = replace(parts, freq=assume_freq, by_hour=(), by_minute=(), by_second=())
    until = draw(st.one_of(st.none(), moments))
    parts = replace(
        parts,
        dtstart=_of_kind(kind, start),
        until=None if until is None else _until(kind, until),
        tzid=ZONE if kind == "zoned" else None,
        count=parts.count if until is None else None,
    )
    for candidate in (
        parts,
        replace(parts, by_set_pos=(), by_week_no=(), by_year_day=(), by_day=()),
    ):
        try:
            rule = validate(candidate)
        except RecurKitError:
            continue
        break
    else:
        assume(False)
    moment = _of_kind(kind if kind != "zoned" else "floating", draw(moments))
    return rule, kind, moment


def _run(rule: Rule, origin: Occurrence, query: Callable[[], Occurrence | None]) -> None:
    with count_expanded_periods() as work:
        try:
            result = query()
        except RecurKitError:
            return
    assert work.count <= _budget(rule, origin, result), (work.count, result)


@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(case=cases())
@example(
    case=(
        Rule.parse("FREQ=DAILY;UNTIL=20260614T090000", datetime(1900, 1, 1, 9)),
        "floating",
        datetime(3000, 1, 1),
    )
)
@example(
    case=(
        Rule.parse("FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30", datetime(2000, 1, 1, 9)),
        "floating",
        datetime(2026, 1, 1),
    )
)
def test_every_public_query_gives_a_value_or_a_recurkit_error_within_a_budget(
    case: tuple[Rule, str, Occurrence],
) -> None:
    rule, _, moment = case
    try:
        rset = RecurrenceSet(rule)
    except RecurKitError:
        return
    dtstart = rule.require_dtstart()
    origin = dtstart if rule.count is not None else moment

    def first() -> Occurrence | None:
        values = list(islice(rset, 3))
        return values[-1] if values else None

    def window() -> Occurrence | None:
        values = list(islice(rset.between(moment, _later(moment)), 5))
        return values[-1] if values else None

    _run(rule, dtstart, first)
    _run(rule, origin, lambda: rset.after(moment))
    _run(rule, origin, lambda: rset.after(moment, inclusive=True))
    _run(rule, origin, lambda: rset.before(moment))
    _run(rule, origin, window)


def _later(value: Occurrence) -> Occurrence:
    try:
        return value + timedelta(days=40)
    except OverflowError:
        return value


def _stamp(value: datetime) -> str:
    return f"{value.year:04d}{value:%m%dT%H%M%S}"


_OBSERVANCE_RULES = st.one_of(
    st.sampled_from(["", "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU"]),
    st.builds(
        lambda freq, interval: f"RRULE:FREQ={freq};INTERVAL={interval}",
        st.sampled_from([f.value for f in Frequency]),
        st.integers(1, 30),
    ),
)
_EVENT_STARTS = st.sampled_from(
    [
        "DTSTART;TZID=Office/Here:{}",
        "DTSTART:{}Z",
        "DTSTART:{}",
        "DTSTART;VALUE=DATE:{:.8}",
    ]
)
_EVENT_RULES = st.sampled_from(
    ["", "RRULE:FREQ=DAILY", "RRULE:FREQ=HOURLY;BYMONTH=2;BYMONTHDAY=30", "DURATION:P1W"]
)


@settings(max_examples=200, suppress_health_check=[HealthCheck.too_slow])
@given(
    observance=_OBSERVANCE_RULES,
    zone_start=moments,
    event_start=moments,
    start_line=_EVENT_STARTS,
    extra=_EVENT_RULES,
)
def test_parse_ics_at_the_calendar_edges_gives_events_or_a_recurkit_error_within_a_budget(
    observance: str, zone_start: datetime, event_start: datetime, start_line: str, extra: str
) -> None:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:x",
        "BEGIN:VTIMEZONE",
        "TZID:Office/Here",
        "BEGIN:STANDARD",
        f"DTSTART:{_stamp(zone_start)}",
        *([observance] if observance else []),
        "TZOFFSETFROM:+0300",
        "TZOFFSETTO:+0100",
        "END:STANDARD",
        "END:VTIMEZONE",
        "BEGIN:VEVENT",
        "UID:a",
        start_line.format(_stamp(event_start)),
        *([extra] if extra else []),
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    with count_expanded_periods() as work:
        try:
            calendar = parse_ics("\r\n".join(lines) + "\r\n")
            for event in calendar:
                list(islice(event.starts(), 3))
                event.end_for(event.start)
        except RecurKitError:
            pass
    assert work.count <= _NO_VALUE
