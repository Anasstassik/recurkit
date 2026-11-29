import pytest

from recurkit import ICalParseError
from recurkit.ical import parse_recurrence

HEAD = "DTSTART:20260105T090000\nRRULE:FREQ=WEEKLY;COUNT=3\n"


@pytest.mark.parametrize(
    ("text", "line", "message"),
    [
        (HEAD + "RDATE:2026-01-07", 3, "RDATE: not a DATE or DATE-TIME value: '2026-01-07'"),
        (HEAD + "RDATE:20260230T090000", 3, "RDATE: invalid date 20260230T090000"),
        (HEAD + "EXDATE:20260112T250000", 3, "EXDATE: invalid time 20260112T250000"),
        (
            HEAD + "SUMMARY:x\nRDATE;VALUE=PERIOD:20260107T090000Z/PT1H",
            4,
            "RDATE values of type PERIOD are not supported",
        ),
        (HEAD + "RDATE;VALUE=TEXT:x", 3, "RDATE cannot have VALUE=TEXT"),
        (HEAD + "RDATE;VALUE=DATE:20260107T090000", 3, "is not a DATE value"),
        (HEAD + "RDATE:20260107T090000Z", 3, "cannot mix floating and UTC values with DTSTART"),
        (HEAD + "RRULE:FREQ=DAILY", 3, "RRULE must appear only once"),
        ("DTSTART:20260105T090000\nDTSTART:20260106T090000\nRRULE:FREQ=DAILY", 2, "DTSTART"),
    ],
    ids=[
        "malformed-date",
        "impossible-date",
        "impossible-time",
        "period",
        "unknown-value-type",
        "date-time-labelled-date",
        "utc-with-floating",
        "two-rrules",
        "two-dtstarts",
    ],
)
def test_ical_errors_carry_the_line_of_the_bad_value(text: str, line: int, message: str) -> None:
    with pytest.raises(ICalParseError) as info:
        parse_recurrence(text)
    assert info.value.line == line
    assert message in info.value.message
    assert str(info.value) == f"line {line}: {info.value.message}"


def test_dtstart_and_rrule_are_required_without_a_line() -> None:
    with pytest.raises(ICalParseError) as missing_start:
        parse_recurrence("RRULE:FREQ=DAILY")
    assert (missing_start.value.line, str(missing_start.value)) == (None, "DTSTART is required")
    with pytest.raises(ICalParseError) as missing_rule:
        parse_recurrence("DTSTART:20260105T090000")
    assert (missing_rule.value.line, str(missing_rule.value)) == (None, "RRULE is required")
