from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import islice, takewhile

from hypothesis import given, settings
from hypothesis import strategies as st

from recurkit import RecurrenceSet, Rule
from recurkit.expand import Occurrence, occurrences
from recurkit.timezones import FakeProvider, TimeZoneProvider, ZoneInfoProvider
from tests.strategies import FAKE_ZONES, dtstarts, explicit_datetimes, rule_texts
from tests.values import moments

FAKE = FakeProvider()
ZONEINFO = ZoneInfoProvider()
UNUSUAL_ZONES = (
    "Australia/Lord_Howe",
    "Pacific/Chatham",
    "Asia/Kathmandu",
    "America/St_Johns",
    "Pacific/Apia",
    "Antarctica/Troll",
    "Europe/Dublin",
)
any_rule = st.sampled_from(("DAILY", "WEEKLY", "MONTHLY", "YEARLY")).flatmap(
    lambda f: rule_texts(f, set_pos=True, wkst=True)
)
HORIZON = timedelta(days=400)
LIMIT = 400


def _key(value: Occurrence) -> datetime:
    assert isinstance(value, datetime)
    return value


@st.composite
def bounded_sets(draw: st.DrawFn) -> RecurrenceSet:
    dtstart = draw(dtstarts)
    kind = draw(st.sampled_from(("floating", "utc", "zoned")))
    tzid = draw(st.sampled_from(FAKE_ZONES)) if kind == "zoned" else None
    start = dtstart.replace(tzinfo=UTC) if kind == "utc" else dtstart
    text = draw(any_rule)
    end = draw(st.sampled_from(("", "count", "until")))
    if end == "count":
        text += f";COUNT={draw(st.integers(1, 60))}"
    elif end == "until":
        until = dtstart + timedelta(
            days=draw(st.integers(0, 300)), minutes=draw(st.integers(0, 59))
        )
        text += f";UNTIL={until:%Y%m%dT%H%M%S}" + ("" if kind == "floating" else "Z")
    rule = Rule.parse(text, dtstart=start, tzid=tzid)
    zone = None if kind == "floating" else UTC
    rdates = [v.replace(tzinfo=zone) for v in draw(explicit_datetimes(dtstart, 300))]
    exdates = [v.replace(tzinfo=zone) for v in draw(explicit_datetimes(dtstart, 300))]
    window = RecurrenceSet(rule, provider=FAKE).between(start, start + HORIZON)
    generated = moments(islice(window, 20))
    if generated:
        exdates += draw(st.lists(st.sampled_from(generated), max_size=3))
        rdates += draw(st.lists(st.sampled_from(generated), max_size=3))
    return RecurrenceSet(rule, rdates=rdates, exdates=exdates, provider=FAKE)


def _walk(rset: RecurrenceSet, high: Occurrence) -> list[Occurrence]:
    rule_only = RecurrenceSet(rset.rule, provider=rset.provider)
    rule_values = islice(takewhile(lambda v: v <= high, rule_only), LIMIT + len(rset.exdates))
    explicit = (v for v in rset.rdates if v <= high)
    every = {*rule_values, *explicit} - rset.exdates
    return sorted(every)[:LIMIT]


@settings(max_examples=200, deadline=None)
@given(rset=bounded_sets(), days=st.integers(-10, 300), length=st.integers(0, 120))
def test_pp1_window_queries_equal_a_walk(rset: RecurrenceSet, days: int, length: int) -> None:
    start = _key(rset.rule.require_dtstart())
    low = _key(rset.coerce(start + timedelta(days=days, minutes=days * 7)))
    high = _key(rset.coerce(low + timedelta(days=length)))
    walk = _walk(rset, high)
    if len(walk) == LIMIT:
        return
    assert list(rset.between(low, high)) == [v for v in walk if low <= _key(v) <= high]
    assert list(rset.between(low, high, inclusive=False)) == [
        v for v in walk if low < _key(v) < high
    ]
    following = next((v for v in walk if _key(v) > low), None)
    if following is not None:
        assert rset.after(low) == following
        assert rset.after(low, inclusive=True) == next(v for v in walk if _key(v) >= low)
    below = [v for v in walk if _key(v) < high]
    assert rset.before(high) == (below[-1] if below else None)
    on_or_below = [v for v in walk if _key(v) <= high]
    assert rset.before(high, inclusive=True) == (on_or_below[-1] if on_or_below else None)


@settings(max_examples=150, deadline=None)
@given(
    text=any_rule,
    days=st.integers(0, 800),
    minutes=st.integers(0, 24 * 60 - 1),
    back=st.integers(0, 900),
)
def test_pp1_queries_near_the_end_of_the_calendar(
    text: str, days: int, minutes: int, back: int
) -> None:
    dtstart = datetime(9997, 1, 1) + timedelta(days=days, minutes=minutes)
    rset = RecurrenceSet(Rule.parse(text, dtstart=dtstart))
    walk = [_key(v) for v in islice(rset, LIMIT)]
    if len(walk) == LIMIT:
        return
    moment = datetime(9999, 12, 31, 23, 59) - timedelta(days=back)
    assert list(rset.between(dtstart, datetime.max)) == walk
    assert rset.after(moment) == next((v for v in walk if v > moment), None)
    below = [v for v in walk if v < moment]
    assert rset.before(moment) == (below[-1] if below else None)
    assert rset.after(datetime.max) is None


@settings(max_examples=150, deadline=None)
@given(
    text=any_rule,
    dtstart=dtstarts,
    days=st.integers(-10, 300),
    length=st.integers(0, 120),
    explicit=st.lists(st.integers(0, 300), max_size=6),
)
def test_pp1_all_day_queries_equal_a_walk(
    text: str, dtstart: datetime, days: int, length: int, explicit: list[int]
) -> None:
    start = dtstart.date()
    extra = [start + timedelta(days=d) for d in explicit]
    rule = Rule.parse(text, dtstart=start)
    rset = RecurrenceSet(rule, rdates=extra[::2], exdates=extra[1::2])
    low = start + timedelta(days=days)
    high = low + timedelta(days=length)
    walk = _walk(rset, high)
    if len(walk) == LIMIT:
        return
    assert list(rset.between(low, high)) == [v for v in walk if low <= v <= high]
    assert list(rset.between(datetime.combine(low, dtstart.time()), high)) == [
        v for v in walk if low <= v <= high
    ]
    below = [v for v in walk if v < high]
    assert rset.before(high) == (below[-1] if below else None)


def _count_equals_until(
    provider: TimeZoneProvider, text: str, start: datetime, tzid: str | None, n: int
) -> None:
    counted = RecurrenceSet(
        Rule.parse(f"{text};COUNT={n}", dtstart=start, tzid=tzid), provider=provider
    )
    low = _key(counted.coerce(start))
    values = list(counted.between(low, low + HORIZON))
    if len(values) < n:
        return
    assert len(values) == n and counted.after(values[-1]) is None
    last = _key(values[-1])
    stamp = f"{last.astimezone(UTC):%Y%m%dT%H%M%SZ}" if tzid else f"{last:%Y%m%dT%H%M%S}"
    bounded = RecurrenceSet(
        Rule.parse(f"{text};UNTIL={stamp}", dtstart=start, tzid=tzid), provider=provider
    )
    assert list(bounded.between(low, last)) == values
    assert bounded.after(last) is None


@settings(max_examples=150, deadline=None)
@given(
    text=any_rule,
    dtstart=dtstarts,
    tzid=st.one_of(st.none(), st.sampled_from(FAKE_ZONES)),
    n=st.integers(1, 40),
)
def test_pp2_count_equals_until_at_the_nth_value(
    text: str, dtstart: datetime, tzid: str | None, n: int
) -> None:
    _count_equals_until(FAKE, text, dtstart, tzid, n)


@settings(max_examples=150, deadline=None)
@given(
    text=st.sampled_from(("DAILY", "WEEKLY", "MONTHLY")).flatmap(lambda f: rule_texts(f)),
    day=st.integers(0, 365 * 3),
    minutes=st.integers(0, 24 * 60 - 1),
    tzid=st.sampled_from(UNUSUAL_ZONES),
    n=st.integers(1, 40),
)
def test_pp2_count_equals_until_in_unusual_zoneinfo_zones(
    text: str, day: int, minutes: int, tzid: str, n: int
) -> None:
    dtstart = datetime(2024, 1, 1) + timedelta(days=day, minutes=minutes)
    _count_equals_until(ZONEINFO, text, dtstart, tzid, n)


def _rule_walls(rule: Rule, end: datetime) -> list[datetime]:
    floating = replace(rule, tzid=None)
    return [_key(v) for v in islice(occurrences(floating, until=end), LIMIT)]


@settings(max_examples=150, deadline=None)
@given(
    text=st.one_of(
        any_rule,
        st.sampled_from(("HOURLY", "MINUTELY")).flatmap(lambda f: rule_texts(f)),
    ),
    dtstart=dtstarts,
    zone=st.one_of(
        st.tuples(st.just(FAKE), st.sampled_from(FAKE_ZONES)),
        st.tuples(st.just(ZONEINFO), st.sampled_from(UNUSUAL_ZONES)),
    ),
)
def test_p8_every_rule_value_is_in_the_set_and_back(
    text: str, dtstart: datetime, zone: tuple[TimeZoneProvider, str]
) -> None:
    provider, tzid = zone
    rule = Rule.parse(text, dtstart=dtstart, tzid=tzid)
    end = dtstart + timedelta(days=60)
    walls = _rule_walls(rule, end)
    if len(walls) == LIMIT:
        return
    first = provider.localize(tzid, dtstart)
    values = list(
        RecurrenceSet(rule, provider=provider).between(first, provider.localize(tzid, end))
    )
    expected = {
        provider.localize(tzid, w) for w in walls if w == dtstart or provider.exists(tzid, w)
    }
    expected = {v for v in expected if v >= first and v.replace(tzinfo=None) <= end}
    assert set(values) == expected
    assert len(values) == len(set(values))
    for value in moments(values):
        wall = provider.to_local(tzid, value)
        assert wall in walls or value == first


GAPS = {
    "Europe/Berlin": datetime(2026, 3, 29, 2),
    "Europe/Kyiv": datetime(2026, 3, 29, 3),
    "America/New_York": datetime(2026, 3, 8, 2),
}
GAP_RULES = (
    "FREQ=HOURLY",
    "FREQ=HOURLY;INTERVAL=2",
    "FREQ=MINUTELY;INTERVAL=15",
    "FREQ=MINUTELY;INTERVAL=25",
    "FREQ=HOURLY;COUNT=5",
    "FREQ=DAILY",
    "FREQ=HOURLY;BYHOUR=1,3,5,7",
)


@settings(max_examples=200, deadline=None)
@given(
    zone=st.sampled_from(sorted(GAPS)),
    text=st.sampled_from(GAP_RULES),
    minute=st.integers(0, 59),
    low_minutes=st.integers(-180, 360),
    length=st.integers(0, 300),
)
def test_pp10_window_queries_find_a_dtstart_moved_out_of_a_gap(
    zone: str, text: str, minute: int, low_minutes: int, length: int
) -> None:
    dtstart = GAPS[zone] + timedelta(minutes=minute)
    rset = RecurrenceSet(Rule.parse(text, dtstart=dtstart, tzid=zone))
    low = next(iter(rset)) - timedelta(hours=3) + timedelta(minutes=low_minutes)
    high = low + timedelta(minutes=length)
    walk = list(takewhile(lambda v: v <= high + timedelta(days=2), islice(rset, 400)))
    assert walk == sorted(set(walk))
    assert list(rset.between(low, high)) == [v for v in walk if low <= v <= high]
    assert rset.after(low) == next((v for v in walk if v > low), None)
    assert rset.after(low, inclusive=True) == next((v for v in walk if v >= low), None)
    assert rset.before(high) == next((v for v in reversed(walk) if v < high), None)
