from datetime import UTC, datetime

import pytest

from recurkit import (
    ICalParseError,
    RecurrenceSet,
    Rule,
    RuleSyntaxError,
    RuleValidationError,
    TimeZoneError,
    parse_ics,
)
from recurkit.rule.parser import parse_date_or_datetime
from recurkit.timezones import PosixProvider, ZoneInfoProvider

START = datetime(2026, 1, 1, 9)
HEADER = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:x\n"


@pytest.mark.parametrize(
    "value",
    [
        "20261332",
        "20260101T250000",
        "20260101T126000",
        "20260101T120061",
        "20260101T120060",
        "2026010",
    ],
)
def test_a_bad_date_value_names_the_text_it_could_not_read(value: str) -> None:
    with pytest.raises(RuleSyntaxError) as caught:
        parse_date_or_datetime(value)
    assert caught.value.text == value


@pytest.mark.parametrize(
    ("text", "position"),
    [
        ("FREQ=WEEKLY;BYDAY=XX", 18),
        ("RRULE:FREQ=DAILY;FOO=1", 17),
        ("RRULE:", 6),
    ],
)
def test_rule_syntax_errors_carry_the_rule_text_and_the_position(text: str, position: int) -> None:
    with pytest.raises(RuleSyntaxError) as caught:
        Rule.parse(text, dtstart=START)
    assert (caught.value.text, caught.value.position) == (text, position)


@pytest.mark.parametrize(
    ("part", "value"),
    [("COUNT", 0), ("BYYEARDAY", 400), ("BYWEEKNO", 60), ("BYSETPOS", 400)],
)
def test_range_errors_name_the_rule_part_and_its_value(part: str, value: int) -> None:
    with pytest.raises(RuleValidationError) as caught:
        Rule.parse(f"FREQ=YEARLY;{part}={value}", dtstart=START)
    assert (caught.value.requirement_id, caught.value.part, caught.value.value) == (
        "RRULE-06",
        part,
        value,
    )


def test_time_zone_errors_name_the_zone() -> None:
    zones = ZoneInfoProvider()
    with pytest.raises(TimeZoneError) as caught:
        zones.resolve("Asia/Tokyo", datetime(1, 1, 1))
    assert caught.value.tzid == "Asia/Tokyo"
    with pytest.raises(TimeZoneError) as caught:
        RecurrenceSet(
            Rule.parse("FREQ=YEARLY", dtstart=datetime(9999, 12, 31, 23), tzid="America/New_York")
        )
    assert caught.value.tzid == "America/New_York"
    with pytest.raises(TimeZoneError) as caught:
        PosixProvider({}).utc_offset("Nope", datetime(2026, 1, 1, tzinfo=UTC))
    assert caught.value.tzid == "Nope"
    with pytest.raises(TimeZoneError) as caught:
        PosixProvider({"Bad": "EET"})
    assert caught.value.tzid == "Bad"


def test_an_error_in_a_duration_names_its_line() -> None:
    text = (
        HEADER
        + "BEGIN:VEVENT\nUID:a\nDTSTART:20260101T090000Z\nDURATION:PT5X\n"
        + "END:VEVENT\nEND:VCALENDAR\n"
    )
    with pytest.raises(ICalParseError) as caught:
        parse_ics(text)
    assert caught.value.line == 7
