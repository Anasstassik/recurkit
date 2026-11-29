from recurkit import parse_ics
from recurkit.ical import fold, format_calendar, format_recurrence, parse_recurrence
from recurkit.timezones import FakeProvider


def test_ical_01_fold_fills_each_line_to_exactly_75_octets() -> None:
    assert fold("X" * 75) == "X" * 75
    assert fold("X" * 76) == "X" * 75 + "\r\n X"
    assert fold("X" * 150).split("\r\n") == ["X" * 75, " " + "X" * 74, " X"]


def test_zoned_set_with_only_utc_values_writes_no_empty_tzid_line() -> None:
    text = (
        "DTSTART;TZID=Fake/EasternEurope:20261020T030000\r\n"
        "RRULE:FREQ=WEEKLY;COUNT=2\r\n"
        "RDATE:20261025T013000Z\r\n"
    )
    rset = parse_recurrence(text, provider=FakeProvider())
    assert format_recurrence(rset) == text


def test_format_calendar_keeps_prodid_and_writes_overrides_after_their_series() -> None:
    calendar = parse_ics(
        "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Team//Planner//EN\n"
        "BEGIN:VEVENT\nUID:standup\nDTSTART:20260105T090000\nRRULE:FREQ=DAILY;COUNT=3\nEND:VEVENT\n"
        "BEGIN:VEVENT\nUID:standup\nRECURRENCE-ID:20260106T090000\n"
        "DTSTART:20260106T100000\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    lines = format_calendar(calendar).split("\r\n")
    assert lines[2] == "PRODID:-//Team//Planner//EN"
    assert lines.count("BEGIN:VEVENT") == 2
    assert lines.index("RECURRENCE-ID:20260106T090000") > lines.index("RRULE:FREQ=DAILY;COUNT=3")
    again = parse_ics(format_calendar(calendar))
    assert [event.overrides for event in again] == [event.overrides for event in calendar]
