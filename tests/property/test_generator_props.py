from datetime import datetime, timedelta
from itertools import islice, pairwise

from hypothesis import given, settings
from hypothesis import strategies as st

from recurkit import Frequency, Rule
from recurkit import calendar_math as cm
from recurkit.expand import Occurrence, occurrences
from tests.property.naive import aligned_with_interval, each_day, matches
from tests.strategies import WEEKDAY_CODES, dtstarts, rule_texts
from tests.values import moments

FREQS = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")
any_rule = st.sampled_from(FREQS).flatmap(lambda f: rule_texts(f, set_pos=True, wkst=True))
no_set_pos = st.sampled_from(FREQS).flatmap(lambda f: rule_texts(f, wkst=True))
WINDOW = timedelta(days=500)


def _within(rule: Rule, end: datetime) -> list[Occurrence]:
    return list(islice(occurrences(rule, until=end), 1000))


@settings(max_examples=150, deadline=None)
@given(text=any_rule, dtstart=dtstarts)
def test_p1_occurrences_strictly_increase(text: str, dtstart: datetime) -> None:
    values = _within(Rule.parse(text, dtstart=dtstart), dtstart + WINDOW)
    assert all(a < b for a, b in pairwise(values))


@settings(max_examples=150, deadline=None)
@given(text=no_set_pos, dtstart=dtstarts)
def test_p2_generator_matches_independent_definition(text: str, dtstart: datetime) -> None:
    rule = Rule.parse(text, dtstart=dtstart)
    last = (dtstart + WINDOW).date()
    expected = {
        d
        for d in each_day(dtstart.date(), last)
        if matches(rule, d) and aligned_with_interval(rule, d)
    }
    end = datetime.combine(last, dtstart.time())
    actual = {value.date() for value in moments(occurrences(rule, until=end))}
    assert actual == expected


@settings(max_examples=150, deadline=None)
@given(text=any_rule, dtstart=dtstarts, n=st.integers(1, 30))
def test_p3_count_gives_first_n_occurrences(text: str, dtstart: datetime, n: int) -> None:
    unbounded = Rule.parse(text, dtstart=dtstart)
    counted = Rule.parse(f"{text};COUNT={n}", dtstart=dtstart)
    horizon = dtstart + timedelta(days=3660)
    assert list(occurrences(counted, until=horizon)) == _within(unbounded, horizon)[:n]


@settings(max_examples=150, deadline=None)
@given(text=any_rule, dtstart=dtstarts, days=st.integers(0, 600))
def test_p4_until_is_an_inclusive_filter(text: str, dtstart: datetime, days: int) -> None:
    until = dtstart + timedelta(days=days)
    bounded = Rule.parse(f"{text};UNTIL={until:%Y%m%dT%H%M%S}", dtstart=dtstart)
    expected = _within(Rule.parse(text, dtstart=dtstart), until)
    assert list(occurrences(bounded)) == expected
    assert all(v <= until for v in expected)


@settings(max_examples=100, deadline=None)
@given(dtstart=dtstarts, k=st.integers(1, 40))
def test_p5_daily_interval_is_every_kth_day(dtstart: datetime, k: int) -> None:
    every = list(islice(occurrences(Rule.parse("FREQ=DAILY", dtstart=dtstart)), 20 * k))
    stepped = list(islice(occurrences(Rule.parse(f"FREQ=DAILY;INTERVAL={k}", dtstart=dtstart)), 20))
    assert stepped == every[::k]


_MINUTE_PARTS = st.fixed_dictionaries(
    {},
    optional={
        "BYHOUR": st.lists(st.integers(0, 23), min_size=1, max_size=3, unique=True),
        "BYMINUTE": st.lists(st.integers(0, 59), min_size=1, max_size=3, unique=True),
    },
).map(lambda parts: "".join(f";{k}={','.join(map(str, v))}" for k, v in parts.items()))
_SUB_DAILY = st.sampled_from(("HOURLY", "MINUTELY")).flatmap(rule_texts)


@settings(max_examples=120, deadline=None)
@given(text=_SUB_DAILY, times=_MINUTE_PARTS, dtstart=dtstarts)
def test_p2_sub_daily_generator_matches_minute_oracle(
    text: str, times: str, dtstart: datetime
) -> None:
    rule = Rule.parse(text + times, dtstart=dtstart)
    end = dtstart + timedelta(days=3)
    hourly = rule.freq is Frequency.HOURLY
    start_hour = dtstart.replace(minute=0, second=0)
    expected: list[datetime] = []
    for step in range(3 * 24 * 60 + 1):
        candidate = dtstart + timedelta(minutes=step)
        if not matches(rule, candidate.date()):
            continue
        if rule.by_hour and candidate.hour not in rule.by_hour:
            continue
        if hourly:
            hours = (candidate.replace(minute=0, second=0) - start_hour) // timedelta(hours=1)
            minute_ok = (
                candidate.minute in rule.by_minute
                if rule.by_minute
                else candidate.minute == dtstart.minute
            )
            if hours % rule.interval == 0 and minute_ok:
                expected.append(candidate)
        elif step % rule.interval == 0 and (
            not rule.by_minute or candidate.minute in rule.by_minute
        ):
            expected.append(candidate)
    assert list(occurrences(rule, until=end)) == expected


@settings(max_examples=100, deadline=None)
@given(
    week=st.sampled_from((52, 53, -52, -53)),
    wkst=st.sampled_from(WEEKDAY_CODES),
    dtstart=dtstarts,
)
def test_rrule_26_by_week_no_52_and_53_match_week_numbering(
    week: int, wkst: str, dtstart: datetime
) -> None:
    rule = Rule.parse(f"FREQ=YEARLY;BYWEEKNO={week};WKST={wkst}", dtstart=dtstart)
    end = dtstart + timedelta(days=366 * 6)
    expected: list[datetime] = []
    for day in each_day(dtstart.date(), end.date()):
        candidate = datetime.combine(day, dtstart.time())
        _, number, total = cm.week_number(day, cm.Weekday.from_code(wkst))
        if number == week or number - total - 1 == week:
            expected.append(candidate)
    assert list(occurrences(rule, until=end)) == expected
