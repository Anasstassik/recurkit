from datetime import UTC, datetime

import pytest

from recurkit import Rule
from recurkit.expand import Occurrence, after, before, between, is_occurrence, occurrences

DAILY = Rule.parse("FREQ=DAILY", dtstart=datetime(2026, 1, 1, 9))
UTC_DAILY = Rule.parse("FREQ=DAILY", dtstart=datetime(2026, 1, 1, 9, tzinfo=UTC))
COUNTED = Rule.parse("FREQ=DAILY;COUNT=10", dtstart=datetime(2026, 1, 1, 9))


def utc(day: int) -> datetime:
    return datetime(2026, 1, day, 9, tzinfo=UTC)


def not_the_second(value: Occurrence) -> bool:
    return value.day != 2


def test_until_argument_limits_every_expand_query() -> None:
    until = datetime(2026, 1, 3, 9)
    assert list(occurrences(DAILY, until=until)) == [datetime(2026, 1, d, 9) for d in (1, 2, 3)]
    window = between(DAILY, datetime(2026, 1, 2), datetime(2026, 1, 31), until=until)
    assert list(window) == [datetime(2026, 1, 2, 9), datetime(2026, 1, 3, 9)]
    assert after(DAILY, datetime(2026, 1, 3, 9), until=until) is None
    assert after(DAILY, datetime(2026, 1, 2, 9), until=until) == datetime(2026, 1, 3, 9)
    assert before(DAILY, datetime(2026, 2, 1), until=until) == datetime(2026, 1, 3, 9)
    assert before(COUNTED, datetime(2026, 2, 1), until=until) == datetime(2026, 1, 3, 9)
    early = Rule.parse("FREQ=DAILY;UNTIL=20260102T090000", dtstart=datetime(2026, 1, 1, 9))
    assert list(between(early, datetime(2026, 1, 1), datetime(2026, 1, 31), until=until)) == [
        datetime(2026, 1, 1, 9),
        datetime(2026, 1, 2, 9),
    ]


@pytest.mark.parametrize(
    ("rule", "until", "expected"),
    [
        (UTC_DAILY, datetime(2026, 1, 3, 9), [utc(1), utc(2), utc(3)]),
        (DAILY, utc(2), [datetime(2026, 1, 1, 9), datetime(2026, 1, 2, 9)]),
    ],
    ids=["floating-until-for-utc-rule", "utc-until-for-floating-rule"],
)
def test_until_argument_takes_the_kind_of_dtstart(
    rule: Rule, until: datetime, expected: list[datetime]
) -> None:
    assert list(occurrences(rule, until=until)) == expected
    low, high = expected[0], expected[0].replace(month=2)
    assert list(between(rule, low, high, until=until)) == expected
    assert before(rule, high, until=until) == expected[-1]


def test_validity_check_reaches_every_expand_query() -> None:
    check = not_the_second
    assert next(occurrences(DAILY, is_valid=check), None) == datetime(2026, 1, 1, 9)
    window = between(DAILY, datetime(2026, 1, 1), datetime(2026, 1, 3, 23), is_valid=check)
    assert list(window) == [datetime(2026, 1, 1, 9), datetime(2026, 1, 3, 9)]
    assert after(DAILY, datetime(2026, 1, 1, 9), is_valid=check) == datetime(2026, 1, 3, 9)
    assert before(DAILY, datetime(2026, 1, 3, 9), is_valid=check) == datetime(2026, 1, 1, 9)
    assert before(COUNTED, datetime(2026, 1, 3, 9), is_valid=check) == datetime(2026, 1, 1, 9)
    assert not is_occurrence(DAILY, datetime(2026, 1, 2, 9), is_valid=check)
    assert is_occurrence(DAILY, datetime(2026, 1, 3, 9), is_valid=check)
    assert list(occurrences(COUNTED, is_valid=check))[1] == datetime(2026, 1, 3, 9)
