from datetime import date, datetime
from itertools import islice

import pytest
from dateutil.rrule import rrulestr
from hypothesis import given, settings
from hypothesis import strategies as st

from recurkit import RecurrenceSet, Rule
from recurkit.expand import after, count_expanded_periods, occurrences, plan_for
from recurkit.expand.defaults import ExpansionPlan
from recurkit.expand.expanders import expand_period
from recurkit.expand.filters import limits_for
from recurkit.expand.periods import period_at
from recurkit.expand.setpos import apply_set_pos, resolve_position
from recurkit.timezones import FakeProvider
from tests.strategies import dtstarts, rule_texts


def _period_with_set_pos(text: str, dtstart: datetime, step: int) -> list[date]:
    plan = plan_for(Rule.parse(text, dtstart=dtstart))
    period = period_at(plan, step)
    assert period is not None
    return apply_set_pos(expand_period(plan, period, limits_for(plan)), plan.by_set_pos)


def test_rrule_22_last_work_day_of_month() -> None:
    text = "FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1"
    start = datetime(2026, 1, 30, 17)
    assert _period_with_set_pos(text, start, 0) == [date(2026, 1, 30)]
    assert _period_with_set_pos(text, start, 4) == [date(2026, 5, 29)]
    third = "FREQ=MONTHLY;BYDAY=TU,WE,TH;BYSETPOS=3"
    assert _period_with_set_pos(third, datetime(1997, 9, 4, 9), 0) == [date(1997, 9, 4)]


def test_positions_outside_the_set_are_ignored() -> None:
    days = [date(2026, 1, d) for d in (5, 12, 19)]
    assert apply_set_pos(days, (4, -4)) == []
    assert apply_set_pos(days, (2, 7)) == [date(2026, 1, 12)]
    assert apply_set_pos([], (1, -1)) == []
    assert resolve_position(-3, 3) == 0
    assert resolve_position(366, 3) is None
    with pytest.raises(ValueError):
        resolve_position(0, 3)


def test_set_pos_result_is_sorted_without_duplicates() -> None:
    days = [date(2026, 1, d) for d in (5, 12, 19)]
    assert apply_set_pos(days, (-1, 1, -3)) == [date(2026, 1, 5), date(2026, 1, 19)]
    assert apply_set_pos(days, ()) == days


@pytest.mark.parametrize(
    "text",
    [
        "FREQ=DAILY;BYMONTHDAY=-2,-4;BYSETPOS=-2,-4",
        "FREQ=DAILY;BYHOUR=9,17;BYSETPOS=3",
        "FREQ=WEEKLY;BYDAY=MO;BYSETPOS=2",
        "FREQ=WEEKLY;BYHOUR=1;BYSETPOS=8",
        "FREQ=MONTHLY;BYMONTHDAY=1,2;BYSETPOS=-3",
        "FREQ=MONTHLY;BYDAY=MO;BYSETPOS=6",
        "FREQ=YEARLY;BYYEARDAY=1;BYSETPOS=2",
        "FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=1,2;BYSETPOS=-25",
        "FREQ=MONTHLY;BYDAY=1MO;BYSETPOS=2",
        "FREQ=MONTHLY;BYDAY=1MO,-1FR;BYSETPOS=3",
        "FREQ=YEARLY;BYDAY=20MO;BYSETPOS=-2",
        "FREQ=YEARLY;BYMONTH=1,7;BYDAY=2TU;BYSETPOS=3",
    ],
)
def test_rrule_22_unreachable_positions_give_no_values_without_walking(text: str) -> None:
    dtstart = datetime(2000, 5, 14, 5, 21)
    rule = Rule.parse(text, dtstart=dtstart)
    zoned = RecurrenceSet(
        Rule.parse(text, dtstart=dtstart, tzid="Fake/EasternEurope"), provider=FakeProvider()
    )
    assert not plan_for(rule).set_pos_reachable()
    with count_expanded_periods() as work:
        assert after(rule, datetime(2001, 1, 1)) is None
        assert list(occurrences(rule)) == []
        assert zoned.after(datetime(2001, 1, 1)) is None
        assert next(iter(zoned), None) is None
    assert work.count == 0


@settings(max_examples=300, deadline=None)
@given(
    text=st.sampled_from(("DAILY", "WEEKLY", "MONTHLY", "YEARLY")).flatmap(
        lambda f: rule_texts(f, set_pos=True)
    ),
    dtstart=dtstarts,
    hours=st.lists(st.integers(0, 23), max_size=2, unique=True),
)
def test_rrule_22_rules_judged_unreachable_have_no_value_in_any_period(
    text: str, dtstart: datetime, hours: list[int]
) -> None:
    if hours:
        text += ";BYHOUR=" + ",".join(map(str, hours))
    plan = plan_for(Rule.parse(text, dtstart=dtstart))
    if plan.set_pos_reachable():
        return
    limits = limits_for(plan)
    for step in range(60):
        period = period_at(plan, step)
        assert period is not None
        values = [v for day in expand_period(plan, period, limits) for v in plan.values_on(day)]
        assert apply_set_pos(values, plan.by_set_pos) == []


def test_rrule_22_fifth_weekday_of_a_month_is_reachable() -> None:
    rule = Rule.parse("FREQ=MONTHLY;BYDAY=FR;BYSETPOS=5;COUNT=3", dtstart=datetime(2026, 1, 1, 9))
    assert list(RecurrenceSet(rule)) == [
        datetime(2026, 1, 30, 9),
        datetime(2026, 5, 29, 9),
        datetime(2026, 7, 31, 9),
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("FREQ=YEARLY;BYMONTH=1,7;BYDAY=2TU;BYSETPOS=2", [date(2026, 7, 14), date(2027, 7, 13)]),
        ("FREQ=MONTHLY;BYDAY=1MO,3MO;BYSETPOS=2", [date(2026, 1, 19), date(2026, 2, 16)]),
        ("FREQ=YEARLY;BYDAY=1MO,-1MO;BYSETPOS=-2", [date(2026, 1, 5), date(2027, 1, 4)]),
    ],
)
def test_rrule_22_numbered_weekdays_count_once_per_month_or_year(
    text: str, expected: list[date]
) -> None:
    dtstart = datetime(2026, 1, 1, 9)
    rule = Rule.parse(text, dtstart=dtstart)
    assert plan_for(rule).set_pos_reachable()
    values = [v.date() for v in islice(occurrences(rule), 2) if isinstance(v, datetime)]
    oracle = [v.date() for v in islice(rrulestr(text, dtstart=dtstart), 2)]
    assert values == oracle == expected


def test_a_period_with_more_values_than_its_bound_is_an_internal_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ExpansionPlan, "values_per_period", lambda self: 1)
    rule = Rule.parse("FREQ=DAILY;BYHOUR=9,17", dtstart=datetime(2026, 1, 1, 9))
    with pytest.raises(AssertionError):
        next(occurrences(rule))
