from datetime import UTC, datetime

import pytest

from recurkit import Rule
from recurkit.rule import describe

NINE = datetime(2026, 1, 1, 9)
WORKDAYS = "BYDAY=MO,TU,WE,TH,FR"
WEEK = "BYDAY=MO,TU,WE,TH,FR,SA,SU"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f"FREQ=MONTHLY;{WORKDAYS};BYSETPOS=1", "monthly on the first weekday at 09:00"),
        (f"FREQ=MONTHLY;{WORKDAYS};BYSETPOS=-1", "monthly on the last weekday at 09:00"),
        (
            f"FREQ=MONTHLY;{WORKDAYS};BYHOUR=9,17;BYSETPOS=-1",
            "monthly on weekdays keeping the last at 09:00 and 17:00",
        ),
        (f"FREQ=DAILY;{WORKDAYS};BYSETPOS=1", "daily on weekdays keeping the 1st at 09:00"),
        (
            f"FREQ=HOURLY;{WEEK};BYSETPOS=-1",
            "hourly on every day of the week keeping the last from 09:00",
        ),
        (f"FREQ=WEEKLY;{WEEK}", "weekly on every day of the week at 09:00"),
        (f"FREQ=WEEKLY;INTERVAL=2;{WEEK}", "every other week on every day of the week at 09:00"),
        (
            "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR,SA",
            "weekly on Monday, Tuesday, Wednesday, Thursday, Friday and Saturday at 09:00",
        ),
        ("FREQ=YEARLY;BYWEEKNO=1", "yearly in week 1 at 09:00"),
        ("FREQ=YEARLY;BYWEEKNO=1,2", "yearly in weeks 1 and 2 at 09:00"),
        ("FREQ=YEARLY;BYWEEKNO=-1", "yearly in the last week of the year at 09:00"),
        ("FREQ=MONTHLY;BYMONTHDAY=1,15", "monthly on the 1st and 15th at 09:00"),
        ("FREQ=MONTHLY;BYMONTHDAY=-1", "monthly on the last day of the month at 09:00"),
        (
            "FREQ=MONTHLY;BYMONTHDAY=-1,-2",
            "monthly on the last and 2nd to last days of the month at 09:00",
        ),
        (
            "FREQ=MONTHLY;BYMONTHDAY=1,15;BYSETPOS=-1",
            "monthly on the 1st and 15th keeping the last at 09:00",
        ),
        ("FREQ=MONTHLY;BYDAY=-2FR", "monthly on the 2nd to last Friday at 09:00"),
        ("FREQ=DAILY;INTERVAL=3", "every 3 days at 09:00"),
        ("FREQ=WEEKLY;INTERVAL=3", "every 3 weeks at 09:00"),
        ("FREQ=DAILY;UNTIL=20260301T090000", "daily at 09:00, until 1 March 2026 09:00"),
        ("FREQ=DAILY;BYHOUR=9;BYMINUTE=0,30;BYSECOND=0", "daily at 09:00:00 and 09:30:00"),
        (
            "FREQ=HOURLY;BYMINUTE=15;BYSECOND=5,10",
            "hourly at minute 15 at seconds 5 and 10 from 09:00",
        ),
        (
            "FREQ=HOURLY;BYMINUTE=15,45;BYSECOND=5",
            "hourly at minutes 15 and 45 at second 5 from 09:00",
        ),
    ],
)
def test_describe_variants_of_each_phrase(text: str, expected: str) -> None:
    assert describe(Rule.parse(text, dtstart=NINE)) == expected


def test_describe_marks_only_a_utc_until_as_utc() -> None:
    rule = Rule.parse("FREQ=DAILY;UNTIL=20260301T090000Z", dtstart=NINE.replace(tzinfo=UTC))
    assert describe(rule) == "daily at 09:00, until 1 March 2026 09:00 UTC"


@pytest.mark.parametrize(
    ("text", "dtstart", "expected"),
    [
        ("FREQ=DAILY", datetime(2026, 1, 1, 9, 10, 30), "daily at 09:10:30"),
        ("FREQ=DAILY", datetime(2026, 1, 1, 9, 10), "daily at 09:10"),
        ("FREQ=HOURLY", datetime(2026, 1, 1, 9, 10, 30), "hourly from 09:10:30"),
    ],
)
def test_describe_names_the_seconds_of_dtstart_when_there_are_any(
    text: str, dtstart: datetime, expected: str
) -> None:
    assert describe(Rule.parse(text, dtstart=dtstart)) == expected
