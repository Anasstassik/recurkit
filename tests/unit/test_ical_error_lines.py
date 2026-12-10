import pytest

from recurkit import ICalParseError, parse_ics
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


def _calendar(*lines: str) -> str:
    head = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:x", "BEGIN:VEVENT"]
    return "\n".join([*head, *lines, "END:VEVENT", "END:VCALENDAR", ""])


@pytest.mark.parametrize(
    ("lines", "line", "message"),
    [
        (["UID:a", "DTSTART:20260105T090000", "SUMMARY:Room 4\\:12"], 7, "invalid escape sequence"),
        (["UID:a", "DTSTART:20260105T090000", "SUMMARY:bell\x07"], 7, "control character"),
        (["UID:b\\x", "DTSTART:20260105T090000"], 5, "invalid escape sequence"),
        (["UID:a", 'DTSTART;TZID="Office,East":20260105T090000'], 6, "cannot contain ','"),
    ],
    ids=["bad-escape", "control-character", "bad-escape-in-uid", "tzid-not-paramtext"],
)
def test_ical_10_errors_in_text_values_carry_their_line(
    lines: list[str], line: int, message: str
) -> None:
    with pytest.raises(ICalParseError, match=message) as bad:
        parse_ics(_calendar(*lines))
    assert bad.value.line == line
