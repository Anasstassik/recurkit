from datetime import datetime

import pytest

from recurkit import Rule, RuleSyntaxError
from recurkit.rule import parse_date_or_datetime


@pytest.mark.parametrize(
    ("text", "position", "message"),
    [
        (";FREQ=DAILY", 0, "empty rule part"),
        ("FREQ=DAILY;;COUNT=2", 11, "empty rule part"),
        ("FREQ=DAILY;COUNT", 11, "rule part 'COUNT' has no '='"),
        ("FREQ=DAILY;COUNT=", 11, "rule part 'COUNT' has an empty value"),
        ("FREQ=DAILY;COLOR=RED", 11, "unknown rule part 'COLOR'"),
        ("FREQ=DAILY;BYMONTH=1,x", 19, "BYMONTH: 'x' is not an integer"),
        ("FREQ=DAILY;INTERVAL=two", 20, "INTERVAL: 'two' is not a number"),
        ("FREQ=DAILY;UNTIL=2026", 17, "UNTIL: not a DATE or DATE-TIME value: '2026'"),
        ("FREQ=DAILY;BYDAY=XX=1", 17, "BYDAY: 'XX=1' is not a weekday"),
    ],
)
def test_rule_syntax_errors_point_at_the_bad_part(text: str, position: int, message: str) -> None:
    with pytest.raises(RuleSyntaxError) as info:
        Rule.parse(text, dtstart=datetime(2026, 1, 1, 9))
    assert (info.value.position, info.value.text) == (position, text)
    assert info.value.message == message
    assert str(info.value) == f"{message} (at position {position})"


def test_rule_text_tolerates_a_trailing_semicolon_and_spaces_around_names() -> None:
    rule = Rule.parse("FREQ=DAILY; COUNT =2;", dtstart=datetime(2026, 1, 1, 9))
    assert rule.to_text() == "FREQ=DAILY;COUNT=2"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("20260101T240000", "invalid time 20260101T240000: hour 24 is over 23"),
        ("20260101T006000", "invalid time 20260101T006000: minute 60 is over 59"),
        ("20260101T235960", "invalid time 20260101T235960 (leap seconds are not supported)"),
        ("20260101T000061", "invalid time 20260101T000061: second 61 is over 59"),
        ("20260229T000000", "invalid date 20260229T000000"),
        ("20260229", "invalid date 20260229"),
    ],
)
def test_date_time_values_reject_each_field_out_of_range(text: str, message: str) -> None:
    with pytest.raises(ValueError) as info:
        parse_date_or_datetime(text)
    assert str(info.value) == message
    assert parse_date_or_datetime("20260101T235959") == datetime(2026, 1, 1, 23, 59, 59)


@pytest.mark.parametrize("until", ["20260101T240000Z", "20260101T006000Z"])
def test_an_hour_or_minute_out_of_range_is_not_reported_as_a_leap_second(until: str) -> None:
    with pytest.raises(RuleSyntaxError) as info:
        Rule.parse(f"FREQ=DAILY;UNTIL={until}", dtstart=datetime(2025, 1, 1, 9))
    assert "leap second" not in info.value.message
    assert "over" in info.value.message
