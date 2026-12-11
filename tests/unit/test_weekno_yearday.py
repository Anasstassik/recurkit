from datetime import date, datetime
from itertools import islice

import pytest

from recurkit import RuleValidationError
from recurkit import calendar_math as cm
from recurkit.calendar_math import Weekday
from recurkit.expand import occurrences
from recurkit.rule import Rule, find_violations, parse_rrule, validate


def _requirement(text: str) -> str:
    with pytest.raises(RuleValidationError) as info:
        validate(parse_rrule(text))
    return info.value.requirement_id


def test_rrule_23_by_year_day_not_with_daily_weekly_monthly() -> None:
    for freq in ("DAILY", "WEEKLY", "MONTHLY"):
        assert _requirement(f"FREQ={freq};BYYEARDAY=100") == "RRULE-23"
    assert not find_violations(parse_rrule("FREQ=YEARLY;BYYEARDAY=1,-1"))
    assert _requirement("FREQ=YEARLY;BYYEARDAY=367") == "RRULE-06"


def test_rrule_24_rrule_25_by_week_no_only_yearly_without_numeric_by_day() -> None:
    assert _requirement("FREQ=MONTHLY;BYWEEKNO=20") == "RRULE-24"
    assert _requirement("FREQ=YEARLY;BYWEEKNO=20;BYDAY=1MO") == "RRULE-25"
    assert _requirement("FREQ=YEARLY;BYWEEKNO=54") == "RRULE-06"
    rule = parse_rrule("FREQ=YEARLY;BYWEEKNO=20,-1;BYYEARDAY=1;BYDAY=MO")
    assert rule.to_text() == "FREQ=YEARLY;BYWEEKNO=20,-1;BYYEARDAY=1;BYDAY=MO"


def test_rrule_26_week_one_has_four_days_of_the_year() -> None:
    assert cm.first_week_start(2026, Weekday.MO) == date(2025, 12, 29)
    assert cm.first_week_start(2027, Weekday.MO) == date(2027, 1, 4)
    assert cm.first_week_start(2026, Weekday.SU) == date(2026, 1, 4)
    assert cm.week_number(date(2027, 1, 1)) == (2026, 53, 53)
    assert cm.week_number(date(2025, 12, 30)) == (2026, 1, 53)
    assert cm.WeekNumbering.for_year(2026).weeks == 53
    assert cm.week_number(date(2026, 11, 16), Weekday.SU) == (2026, 46, 52)


def test_by_week_no_and_by_year_day_expand_yearly() -> None:
    start = datetime(2026, 1, 1, 9)
    last_week = list(
        islice(occurrences(Rule.parse("FREQ=YEARLY;BYWEEKNO=-1;BYDAY=FR", dtstart=start)), 2)
    )
    assert last_week == [datetime(2027, 1, 1, 9), datetime(2027, 12, 31, 9)]
    whole_week = list(occurrences(Rule.parse("FREQ=YEARLY;BYWEEKNO=1;COUNT=7", dtstart=start)))
    assert [d.day for d in whole_week] == [1, 2, 3, 4, 4, 5, 6]
    yearly_last_day = list(
        islice(occurrences(Rule.parse("FREQ=YEARLY;BYYEARDAY=-1,60", dtstart=start)), 4)
    )
    assert yearly_last_day == [
        datetime(2026, 3, 1, 9),
        datetime(2026, 12, 31, 9),
        datetime(2027, 3, 1, 9),
        datetime(2027, 12, 31, 9),
    ]


def test_negative_by_year_day_counts_from_the_end_of_a_leap_year() -> None:
    rule = Rule.parse("FREQ=YEARLY;BYYEARDAY=-1,-366;COUNT=2", dtstart=datetime(2024, 1, 1, 9))
    assert list(occurrences(rule)) == [datetime(2024, 1, 1, 9), datetime(2024, 12, 31, 9)]


def test_d06_cases_follow_rfc_5545_where_dateutil_diverges() -> None:
    both_weekdays = Rule.parse(
        "FREQ=MONTHLY;BYDAY=MO,-1FR;COUNT=6", dtstart=datetime(2026, 1, 1, 9)
    )
    assert [d.day for d in occurrences(both_weekdays)] == [5, 12, 19, 26, 30, 2]
    too_high_ordinal = Rule.parse(
        "FREQ=YEARLY;BYMONTH=7;BYDAY=51SA;COUNT=1", dtstart=datetime(2026, 1, 1, 9)
    )
    assert list(occurrences(too_high_ordinal)) == []
    cross_year_positive = Rule.parse(
        "FREQ=YEARLY;BYWEEKNO=53;BYDAY=FR", dtstart=datetime(2026, 1, 1, 9)
    )
    assert next(occurrences(cross_year_positive)) == datetime(2027, 1, 1, 9)
    cross_year_negative = Rule.parse(
        "FREQ=YEARLY;BYWEEKNO=-1;BYDAY=FR", dtstart=datetime(2021, 1, 1, 9)
    )
    assert next(occurrences(cross_year_negative)) == datetime(2021, 1, 1, 9)
    next_week_year_negative = Rule.parse(
        "FREQ=YEARLY;BYWEEKNO=-53;BYDAY=MO", dtstart=datetime(2025, 1, 1, 9)
    )
    assert next(occurrences(next_week_year_negative)) == datetime(2025, 12, 29, 9)
