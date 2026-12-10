from datetime import date, datetime
from itertools import islice

import pytest

from recurkit import Rule
from recurkit.expand import occurrences

FEBRUARY_DAYS = ",".join(str(day) for day in range(32, 60))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "FREQ=YEARLY;COUNT=4;BYYEARDAY=1,2,32,33;BYMONTHDAY=1",
            ["2026-01-01", "2026-02-01", "2027-01-01", "2027-02-01"],
        ),
        (
            "FREQ=YEARLY;COUNT=3;BYYEARDAY=1,32,33;BYMONTH=2",
            ["2026-02-01", "2026-02-02", "2027-02-01"],
        ),
        (
            "FREQ=YEARLY;COUNT=4;BYYEARDAY=1,2,3,4,5,6,7,8,9,10;BYDAY=1MO",
            ["2026-01-05", "2027-01-04", "2028-01-03", "2029-01-01"],
        ),
        (
            f"FREQ=YEARLY;COUNT=3;BYMONTH=2;BYYEARDAY={FEBRUARY_DAYS};BYDAY=1MO",
            ["2026-02-02", "2027-02-01", "2028-02-07"],
        ),
        (
            f"FREQ=YEARLY;COUNT=3;BYMONTH=2;BYYEARDAY={FEBRUARY_DAYS};BYDAY=-1MO",
            ["2026-02-23", "2027-02-22", "2028-02-28"],
        ),
        (
            "FREQ=YEARLY;COUNT=3;BYWEEKNO=10;BYMONTHDAY=1,2,3,4,5,6,7,8,9,10",
            ["2026-03-02", "2026-03-03", "2026-03-04"],
        ),
        (
            "FREQ=YEARLY;COUNT=4;BYWEEKNO=1;BYDAY=SU",
            ["2026-01-04", "2027-01-10", "2028-01-09", "2029-01-07"],
        ),
        (
            "FREQ=YEARLY;COUNT=4;BYWEEKNO=1;BYDAY=SU;WKST=SU",
            ["2026-01-04", "2027-01-03", "2028-01-02", "2028-12-31"],
        ),
        ("FREQ=YEARLY;COUNT=3;BYDAY=20MO", ["2026-05-18", "2027-05-17", "2028-05-15"]),
    ],
    ids=[
        "yearday-and-monthday",
        "yearday-and-month",
        "yearday-and-first-monday-of-year",
        "yearday-month-and-first-monday-of-month",
        "yearday-month-and-last-monday-of-month",
        "weekno-and-monthday",
        "weekno-with-monday-weeks",
        "weekno-with-sunday-weeks",
        "twentieth-monday-of-year",
    ],
)
def test_yearly_number_parts_combine_as_limits(text: str, expected: list[str]) -> None:
    rule = Rule.parse(text, dtstart=datetime(2026, 1, 1, 9))
    days = [value.date() for value in occurrences(rule) if isinstance(value, datetime)]
    assert days == [date.fromisoformat(day) for day in expected]


def test_rrule_20_numbered_weekday_with_by_month_and_by_month_day_only_filters_the_days() -> None:
    rule = Rule.parse("FREQ=YEARLY;BYMONTH=1,2,4;BYMONTHDAY=1;BYDAY=1MO", datetime(2020, 1, 1, 9))
    assert list(islice(occurrences(rule), 4)) == [
        datetime(2021, 2, 1, 9),
        datetime(2024, 1, 1, 9),
        datetime(2024, 4, 1, 9),
        datetime(2027, 2, 1, 9),
    ]
