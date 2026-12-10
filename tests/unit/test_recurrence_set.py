from datetime import UTC, date, datetime, timedelta, timezone
from itertools import islice

import pytest

from recurkit import Rule, RuleValidationError
from recurkit.recurrence_set import RecurrenceSet, merge_unique

WEEKLY = Rule.parse("FREQ=WEEKLY;COUNT=4", dtstart=datetime(2026, 11, 16, 10))


def test_rset_01_rule_plus_rdate_minus_exdate() -> None:
    rset = RecurrenceSet(
        WEEKLY,
        rdates=[datetime(2026, 11, 20, 15), datetime(2026, 11, 17, 9)],
        exdates=[datetime(2026, 11, 23, 10)],
    )
    assert list(rset) == [
        datetime(2026, 11, 16, 10),
        datetime(2026, 11, 17, 9),
        datetime(2026, 11, 20, 15),
        datetime(2026, 11, 30, 10),
        datetime(2026, 12, 7, 10),
    ]


def test_rset_02_exdate_wins_over_rdate_and_rule() -> None:
    clash = datetime(2026, 11, 18, 12)
    rset = RecurrenceSet(WEEKLY, rdates=[clash], exdates=[clash, datetime(2026, 11, 16, 10)])
    assert clash not in list(rset)
    assert next(iter(rset)) == datetime(2026, 11, 23, 10)
    assert len(list(RecurrenceSet(WEEKLY, exdates=[datetime(2026, 11, 23, 11)]))) == 4


def test_rset_03_duplicates_from_rule_and_rdate_appear_once() -> None:
    rset = RecurrenceSet(WEEKLY, rdates=[datetime(2026, 11, 23, 10), datetime(2026, 11, 23, 10)])
    values = list(rset)
    assert values.count(datetime(2026, 11, 23, 10)) == 1
    assert len(values) == 4
    days = [date(2026, 1, d) for d in range(1, 6)]
    merged = merge_unique([days[0], days[2], days[4]], [days[0], days[1], days[2]], [])
    assert list(merged) == [days[0], days[1], days[2], days[4]]


def test_unsynchronized_dtstart_is_not_force_added() -> None:
    rule = Rule.parse("FREQ=MONTHLY;BYDAY=2TU;COUNT=6", dtstart=datetime(2026, 1, 6, 10))
    values = list(RecurrenceSet(rule))
    assert datetime(2026, 1, 6, 10) not in values
    assert len(values) == 6
    infinite = RecurrenceSet(Rule.parse("FREQ=DAILY", dtstart=datetime(2026, 1, 1, 8)))
    assert len(list(islice(infinite, 1000))) == 1000
    assert "FREQ=DAILY" in repr(infinite)


@pytest.mark.parametrize(
    ("rdates", "exdates"),
    [
        ([date(2026, 11, 20)], []),
        ([], [datetime(2026, 11, 20, tzinfo=UTC)]),
        ([datetime(2026, 11, 20, 12, tzinfo=timezone(timedelta(hours=2)))], []),
    ],
    ids=["date-in-timed-series", "utc-exdate-in-floating-series", "zoned-rdate-in-floating"],
)
def test_rset_04_explicit_values_must_match_dtstart_kind(
    rdates: list[date], exdates: list[date]
) -> None:
    with pytest.raises(RuleValidationError, match="RSET-04"):
        RecurrenceSet(WEEKLY, rdates=rdates, exdates=exdates)
