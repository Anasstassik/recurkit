from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from itertools import islice, pairwise, takewhile

from hypothesis import example, given, settings
from hypothesis import strategies as st

from recurkit import RecurrenceSet, Rule
from recurkit.expand import Occurrence, occurrences
from recurkit.recurrence_set import ValueKind
from recurkit.timezones import FakeProvider
from tests.strategies import FAKE_ZONES, dtstarts, explicit_datetimes, rule_texts
from tests.values import moment, moments

FAKE = FakeProvider()
any_rule = st.sampled_from(("DAILY", "WEEKLY", "MONTHLY", "YEARLY")).flatmap(
    lambda f: rule_texts(f, set_pos=True, wkst=True)
)
HORIZON = timedelta(days=200)


@st.composite
def floating_sets(draw: st.DrawFn) -> tuple[Rule, list[datetime], list[datetime]]:
    dtstart = draw(dtstarts)
    rule = Rule.parse(draw(any_rule), dtstart=dtstart)
    generated = moments(islice(occurrences(rule, until=dtstart + HORIZON), 30))
    rdates, exdates = draw(explicit_datetimes(dtstart)), draw(explicit_datetimes(dtstart))
    if generated:
        rdates += draw(st.lists(st.sampled_from(generated), max_size=3))
        exdates += draw(st.lists(st.sampled_from(generated), max_size=3))
    return rule, rdates, exdates


@given(case=floating_sets())
def test_p6_set_is_rule_minus_exdate_plus_rdate(
    case: tuple[Rule, list[datetime], list[datetime]],
) -> None:
    rule, rdates, exdates = case
    start = rule.require_dtstart()
    assert isinstance(start, datetime)
    end = start + HORIZON
    actual = list(RecurrenceSet(rule, rdates=rdates, exdates=exdates).between(start, end))
    generated = set(occurrences(rule, until=end))
    expected = sorted((generated | {d for d in rdates if start <= d <= end}) - set(exdates))
    assert actual == expected
    assert len(actual) == len(set(actual))


@given(text=any_rule, dtstart=dtstarts, tzid=st.sampled_from(FAKE_ZONES))
@example(text="FREQ=DAILY;WKST=MO", dtstart=datetime(2017, 3, 26, 1), tzid="Fake/NegativeDST")
def test_p8_local_time_is_kept_and_instants_increase(
    text: str, dtstart: datetime, tzid: str
) -> None:
    rule = Rule.parse(text, dtstart=dtstart, tzid=tzid)
    end = dtstart + HORIZON
    instances = list(RecurrenceSet(rule, provider=FAKE).between(dtstart, end))
    generated = set(occurrences(replace(rule, tzid=None), until=end + timedelta(days=1)))
    shifted_start = FAKE.localize(tzid, dtstart)
    for value in instances:
        assert isinstance(value, datetime)
        local = value.replace(tzinfo=None)
        if value != shifted_start:
            assert local in generated
            assert FAKE.to_local(tzid, value) == local
    instants = [v.astimezone(UTC) for v in instances if isinstance(v, datetime)]
    assert all(a < b for a, b in pairwise(instants))


SERIES_KINDS = st.sampled_from(("all-day", "floating", "utc", "zoned"))
OFFSETS = st.integers(-12 * 4, 14 * 4).map(lambda q: timezone(timedelta(minutes=15 * q)))


@st.composite
def sets_of_every_kind(draw: st.DrawFn) -> RecurrenceSet:
    kind, start = draw(SERIES_KINDS), draw(dtstarts)
    explicit = draw(explicit_datetimes(start)) + draw(explicit_datetimes(start))
    split = draw(st.integers(0, len(explicit)))
    if kind == "all-day":
        rule = Rule.parse(draw(any_rule), dtstart=start.date())
        values: list[Occurrence] = [v.date() for v in explicit]
    elif kind == "floating":
        rule = Rule.parse(draw(any_rule), dtstart=start)
        values = list(explicit)
    else:
        aware = start.replace(tzinfo=UTC) if kind == "utc" else start
        tzid = draw(st.sampled_from(FAKE_ZONES)) if kind == "zoned" else None
        rule = Rule.parse(draw(any_rule), dtstart=aware, tzid=tzid)
        forms = st.one_of(st.just(None), OFFSETS) if kind == "zoned" else OFFSETS
        values = [v.replace(tzinfo=draw(forms)) for v in explicit]
    return RecurrenceSet(rule, rdates=values[:split], exdates=values[split:], provider=FAKE)


@given(rset=sets_of_every_kind())
def test_pp3_every_value_has_the_kind_of_dtstart(rset: RecurrenceSet) -> None:
    start = rset.rule.require_dtstart()
    end = start + HORIZON
    for value in rset.between(start, end):
        assert rset.kind.accepts(value)
        if rset.kind is ValueKind.UTC:
            assert isinstance(value, datetime) and value.utcoffset() == timedelta(0)
        if rset.kind is ValueKind.ZONED:
            assert isinstance(value, datetime) and value.tzname() == rset.tzid
            assert rset.frame is not None
            assert rset.frame.to_local(value) == value.replace(tzinfo=None)


SUB_DAILY_RULES = st.sampled_from(("HOURLY", "MINUTELY", "SECONDLY")).flatmap(
    lambda f: rule_texts(f, set_pos=True)
)


@settings(max_examples=150, deadline=None)
@given(text=SUB_DAILY_RULES, dtstart=dtstarts, offset=OFFSETS)
def test_pp3_utc_sub_daily_sets_shift_the_floating_values_to_utc(
    text: str, dtstart: datetime, offset: timezone
) -> None:
    floating = Rule.parse(text, dtstart=dtstart)
    utc = RecurrenceSet(Rule.parse(text, dtstart=dtstart.replace(tzinfo=UTC)))
    high = dtstart + timedelta(days=3)
    expected = [
        moment(v).replace(tzinfo=UTC) for v in islice(occurrences(floating, until=high), 30)
    ]
    low = dtstart.replace(tzinfo=UTC).astimezone(offset)
    assert list(islice(utc.between(low, high.replace(tzinfo=UTC)), 30)) == expected


def _independent_zoned_walk(rule: Rule, tzid: str, high: datetime) -> list[datetime]:
    dtstart = moment(rule.require_dtstart())
    floating = replace(rule, tzid=None)
    limit = FAKE.to_local(tzid, high) + timedelta(days=2)
    raw = [moment(v) for v in islice(occurrences(floating, until=limit), 4000)]
    first = FAKE.localize(tzid, dtstart)
    first_wall = dtstart if FAKE.exists(tzid, dtstart) else first.replace(tzinfo=None)
    placed: set[datetime] = set()
    if raw and raw[0] == dtstart and first <= high:
        placed.add(first)
    for wall in raw:
        if wall > first_wall and FAKE.exists(tzid, wall):
            instant = FAKE.localize(tzid, wall)
            if instant <= high:
                placed.add(instant)
    return sorted(placed)


@settings(max_examples=100, deadline=None)
@given(
    text=st.sampled_from(("HOURLY", "MINUTELY")).flatmap(lambda f: rule_texts(f, set_pos=True)),
    tzid=st.sampled_from(FAKE_ZONES),
    day=st.integers(0, 365),
    minute=st.integers(0, 24 * 60 - 1),
    hours=st.integers(0, 12),
)
def test_pp1_zoned_sub_daily_queries_equal_a_walk(
    text: str, tzid: str, day: int, minute: int, hours: int
) -> None:
    dtstart = datetime(2026, 1, 1) + timedelta(days=day, minutes=minute)
    parsed = Rule.parse(text, dtstart=dtstart, tzid=tzid)
    rset = RecurrenceSet(parsed, provider=FAKE)
    low = FAKE.localize(tzid, dtstart) + timedelta(hours=1)
    high = low + timedelta(hours=hours)
    walk = _independent_zoned_walk(parsed, tzid, high)
    inside = [v for v in walk if low <= v <= high]
    assert list(rset.between(low, high)) == inside
    following = next((v for v in walk if v > low), None)
    if following is not None:
        assert rset.after(low) == following
    below = [v for v in walk if v < high]
    assert rset.before(high) == (below[-1] if below else None)


TRANSITIONS = (
    ("Fake/EasternEurope", datetime(2026, 3, 29, 3, 0)),
    ("Fake/EasternEurope", datetime(2026, 10, 25, 3, 0)),
    ("Fake/HalfHour", datetime(2026, 4, 6, 1, 30)),
    ("Fake/HalfHour", datetime(2026, 10, 5, 2, 0)),
    ("Fake/NegativeDST", datetime(2026, 3, 29, 2, 0)),
    ("Fake/NegativeDST", datetime(2026, 10, 25, 1, 0)),
    ("Fake/OneShot", datetime(2026, 11, 16, 14, 0)),
)
SUB_DAILY_DST = st.one_of(
    st.integers(1, 90).map(lambda n: f"FREQ=MINUTELY;INTERVAL={n}"),
    st.integers(1, 3).map(lambda n: f"FREQ=HOURLY;INTERVAL={n};BYMINUTE=0,20,45"),
    st.just("FREQ=DAILY;BYHOUR=1,2,3,4;BYMINUTE=15,30"),
)


@settings(deadline=None)
@given(
    text=SUB_DAILY_DST,
    transition=st.sampled_from(TRANSITIONS),
    minutes=st.integers(-180, 180),
    count=st.one_of(st.none(), st.integers(1, 40)),
)
def test_tz_03_zoned_sub_daily_values_exist_increase_and_follow_the_rule(
    text: str, transition: tuple[str, datetime], minutes: int, count: int | None
) -> None:
    tzid, wall = transition
    dtstart = wall + timedelta(minutes=minutes)
    rule = Rule.parse(text + (f";COUNT={count}" if count else ""), dtstart=dtstart, tzid=tzid)
    end = dtstart + timedelta(hours=8)
    rset = RecurrenceSet(rule, provider=FAKE)
    values = list(takewhile(lambda v: v.replace(tzinfo=None) <= end, map(moment, rset)))
    start = FAKE.localize(tzid, dtstart)
    assert all(a < b for a, b in pairwise(values))
    assert not values or values[0] >= start
    later = [v.replace(tzinfo=None) for v in values if v != start]
    floating = replace(rule, tzid=None, count=None)
    walls = takewhile(lambda v: v <= end, map(moment, occurrences(floating)))
    first = start.replace(tzinfo=None)
    expected = [w for w in walls if w > first and FAKE.exists(tzid, w)]
    assert later == expected[: len(later)]
    assert later == expected or len(values) == count
    assert count is None or len(values) <= count
