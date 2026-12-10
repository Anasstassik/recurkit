from datetime import date, datetime, time

import pytest

from recurkit import Frequency, Rule, Weekday
from recurkit.expand import plan_for
from recurkit.expand.defaults import NthWeekday, day_frequency

DTSTART = datetime(2026, 3, 15, 10, 30)


def test_rrule_18_monthly_and_yearly_take_day_and_month_from_dtstart() -> None:
    monthly = plan_for(Rule.parse("FREQ=MONTHLY", dtstart=DTSTART))
    assert monthly.by_month_day == (15,)
    assert monthly.by_month == frozenset()
    yearly = plan_for(Rule.parse("FREQ=YEARLY", dtstart=DTSTART))
    assert yearly.by_month == frozenset({3})
    assert yearly.by_month_day == (15,)
    by_month = plan_for(Rule.parse("FREQ=YEARLY;BYMONTH=1,7", dtstart=DTSTART))
    assert by_month.by_month == frozenset({1, 7})
    assert by_month.by_month_day == (15,)


def test_rrule_18_weekly_takes_weekday_from_dtstart() -> None:
    weekly = plan_for(Rule.parse("FREQ=WEEKLY;INTERVAL=2", dtstart=DTSTART))
    assert weekly.weekdays == frozenset({Weekday.SU})
    explicit = plan_for(Rule.parse("FREQ=WEEKLY;BYDAY=MO,WE", dtstart=DTSTART))
    assert explicit.weekdays == frozenset({Weekday.MO, Weekday.WE})
    daily = plan_for(Rule.parse("FREQ=DAILY", dtstart=DTSTART))
    assert not daily.weekdays and not daily.by_month_day and not daily.by_month


def test_explicit_parts_are_not_overridden_and_are_normalized() -> None:
    plan = plan_for(
        Rule.parse("FREQ=YEARLY;BYDAY=-1FR,MO,-1FR,2TU;BYSETPOS=3,1,3", dtstart=DTSTART)
    )
    assert plan.by_month == frozenset()
    assert plan.by_month_day == ()
    assert plan.weekdays == frozenset({Weekday.MO})
    assert plan.nth_weekdays == (NthWeekday(Weekday.TU, 2), NthWeekday(Weekday.FR, -1))
    assert plan.by_set_pos == (1, 3)
    assert plan.times == (time(10, 30),)
    assert plan.values_on(date(2026, 4, 1)) == [datetime(2026, 4, 1, 10, 30)]
    assert plan_for(Rule.parse("FREQ=DAILY", dtstart=date(2026, 1, 1))).times == ()


def test_monthly_interval_reaches_a_month_exactly_when_its_cycle_passes_it() -> None:
    for interval in range(1, 25):
        for start_month in range(1, 13):
            visited = {(start_month - 1 + k * interval) % 12 + 1 for k in range(12)}
            for month in range(1, 13):
                rule = Rule(
                    Frequency.MONTHLY,
                    interval=interval,
                    by_month=(month,),
                    dtstart=datetime(2026, start_month, 1, 9),
                )
                assert plan_for(rule).months_reachable() is (month in visited)


def test_a_day_level_plan_refuses_a_sub_daily_frequency() -> None:
    with pytest.raises(ValueError, match="HOURLY has no day-level plan"):
        day_frequency(Frequency.HOURLY)
    assert day_frequency(Frequency.DAILY) is Frequency.DAILY
