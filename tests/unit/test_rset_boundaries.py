from datetime import UTC, date, datetime

import pytest

from recurkit import RecurrenceSet, Rule, RuleValidationError

FLOATING = RecurrenceSet(Rule.parse("FREQ=DAILY", dtstart=datetime(2026, 1, 1, 9)))
ALL_DAY = RecurrenceSet(Rule.parse("FREQ=DAILY", dtstart=date(2026, 1, 1)))
UTC_SET = RecurrenceSet(Rule.parse("FREQ=DAILY", dtstart=datetime(2026, 1, 1, 9, tzinfo=UTC)))


def test_zero_length_window_holds_only_its_bound() -> None:
    moment = datetime(2026, 1, 5, 9)
    assert list(FLOATING.between(moment, moment)) == [moment]
    assert list(FLOATING.between(moment, moment, inclusive=False)) == []
    assert list(FLOATING.between(datetime(2026, 1, 5, 10), datetime(2026, 1, 5, 10))) == []
    with pytest.raises(ValueError, match=r"^the end of the window is before its start$"):
        list(FLOATING.between(datetime(2026, 1, 6), datetime(2026, 1, 5)))


def test_after_and_before_honour_inclusive_at_the_bound() -> None:
    moment = datetime(2026, 1, 5, 9)
    assert FLOATING.before(moment) == datetime(2026, 1, 4, 9)
    assert FLOATING.before(moment, inclusive=True) == moment
    assert FLOATING.after(moment) == datetime(2026, 1, 6, 9)
    assert FLOATING.after(moment, inclusive=True) == moment
    counted = RecurrenceSet(Rule.parse("FREQ=DAILY;COUNT=9", dtstart=datetime(2026, 1, 1, 9)))
    assert counted.before(moment, inclusive=True) == moment
    assert counted.before(moment) == datetime(2026, 1, 4, 9)


def test_date_bounds_on_all_day_and_utc_sets() -> None:
    assert list(ALL_DAY.between(date(2026, 1, 2), date(2026, 1, 3))) == [
        date(2026, 1, 2),
        date(2026, 1, 3),
    ]
    assert ALL_DAY.after(datetime(2026, 1, 2, 18)) == date(2026, 1, 3)
    assert ALL_DAY.before(datetime(2026, 1, 2, 18), inclusive=True) == date(2026, 1, 2)
    assert list(UTC_SET.between(date(2026, 1, 2), date(2026, 1, 3))) == [
        datetime(2026, 1, 2, 9, tzinfo=UTC)
    ]
    assert UTC_SET.coerce(date(2026, 1, 2)) == datetime(2026, 1, 2, tzinfo=UTC)
    with pytest.raises(TypeError, match="both be naive or both be aware"):
        UTC_SET.after(datetime(2026, 1, 2))


def test_rset_04_rejects_a_datetime_rdate_in_an_all_day_set() -> None:
    rule = Rule.parse("FREQ=WEEKLY;COUNT=2", dtstart=date(2026, 1, 5))
    with pytest.raises(RuleValidationError, match="not the same kind of value") as info:
        RecurrenceSet(rule, rdates=[datetime(2026, 1, 7, 9)])
    assert info.value.requirement_id == "RSET-04"
    with pytest.raises(RuleValidationError):
        RecurrenceSet(rule, exdates=[datetime(2026, 1, 12)])


def test_rset_window_stops_at_an_until_before_its_end() -> None:
    rule = Rule.parse("FREQ=DAILY;UNTIL=20260103T090000", dtstart=datetime(2026, 1, 1, 9))
    rset = RecurrenceSet(rule, rdates=[datetime(2026, 1, 20, 9)])
    assert list(rset.between(datetime(2026, 1, 2), datetime(2026, 1, 31))) == [
        datetime(2026, 1, 2, 9),
        datetime(2026, 1, 3, 9),
        datetime(2026, 1, 20, 9),
    ]
    assert rset.before(datetime(2026, 1, 19)) == datetime(2026, 1, 3, 9)
    assert rset.after(datetime(2026, 1, 3, 9)) == datetime(2026, 1, 20, 9)
