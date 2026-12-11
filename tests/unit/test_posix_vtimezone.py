from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from recurkit import RuleValidationError, TimeZoneError, parse_ics
from recurkit.ical import (
    VTimezone,
    VTimezoneProvider,
    format_calendar,
    format_utc_offset,
    format_vtimezone,
    vtimezone_from_posix,
)
from recurkit.ical.calendar import Calendar
from recurkit.timezones import PosixProvider, parse_posix_tz
from tests.conftest import DATA
from tests.unit.test_ical_vtimezone import HEADER, NEW_YORK_1967

KYIV = """BEGIN:VTIMEZONE
TZID:Europe/Kyiv
BEGIN:DAYLIGHT
DTSTART:19700329T030000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU
TZOFFSETFROM:+0200
TZOFFSETTO:+0300
END:DAYLIGHT
BEGIN:STANDARD
DTSTART:19701025T040000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU
TZOFFSETFROM:+0300
TZOFFSETTO:+0200
END:STANDARD
END:VTIMEZONE"""


def test_posix_provider_answers_for_its_zones_only() -> None:
    zones = PosixProvider({"Europe/Kyiv": "EET-2EEST,M3.5.0/3,M10.5.0/4"})
    summer = datetime(2026, 7, 1, tzinfo=UTC)
    assert zones.utc_offset("Europe/Kyiv", summer) == timedelta(hours=3)
    assert zones.add("Asia/Kolkata", "IST-5:30").standard == timedelta(hours=5, minutes=30)
    assert zones.zone_names == ("Asia/Kolkata", "Europe/Kyiv")
    with pytest.raises(TimeZoneError, match="unknown time zone"):
        zones.zone("Mars/Olympus")
    with pytest.raises(TimeZoneError, match="malformed POSIX"):
        zones.add("Bad/Zone", "EET-2EEST,M3.5.0")


def test_vtimezone_text_from_a_posix_string() -> None:
    zone = vtimezone_from_posix(parse_posix_tz("Europe/Kyiv", "EET-2EEST,M3.5.0/3,M10.5.0/4"))
    assert "\n".join(format_vtimezone(zone)) == KYIV
    fixed = vtimezone_from_posix(parse_posix_tz("Asia/Kolkata", "IST-5:30"), since=2000)
    assert format_vtimezone(fixed)[2:6] == [
        "BEGIN:STANDARD",
        "DTSTART:20000101T000000",
        "TZOFFSETFROM:+0530",
        "TZOFFSETTO:+0530",
    ]


def test_julian_and_zero_based_days_become_yearly_rules() -> None:
    zone = vtimezone_from_posix(parse_posix_tz("Test/Days", "XST3XDT,J60,300/1"))
    lines = format_vtimezone(zone)
    assert "RRULE:FREQ=YEARLY;BYMONTH=3;BYMONTHDAY=1" in lines
    assert "RRULE:FREQ=YEARLY;BYYEARDAY=301" in lines
    posix = PosixProvider({"Test/Days": "XST3XDT,J60,300/1"})
    written = VTimezoneProvider([zone])
    for year in (2023, 2024):
        for month in range(1, 13):
            instant = datetime(year, month, 1, 3, 30, tzinfo=UTC)
            assert written.utc_offset("Test/Days", instant) == posix.utc_offset(
                "Test/Days", instant
            )
    with pytest.raises(TimeZoneError, match="0-24 h"):
        vtimezone_from_posix(parse_posix_tz("Test/Late", "XST3XDT,M3.2.0/26,M11.1.0"))


def test_utc_offsets_are_written_with_seconds_only_when_needed() -> None:
    assert format_utc_offset(timedelta(seconds=1)) == "+000001"
    assert format_utc_offset(-timedelta(hours=23, minutes=59, seconds=59)) == "-235959"
    assert format_utc_offset(timedelta(hours=-5)) == "-0500"
    assert format_utc_offset(timedelta(0)) == "+0000"
    assert format_utc_offset(timedelta(minutes=-17, seconds=-30)) == "-001730"
    with pytest.raises(ValueError, match="UTC-OFFSET"):
        format_utc_offset(timedelta(hours=24))


def _without_lines(calendar: Calendar) -> list[VTimezone]:
    return [
        replace(zone, line=0, observances=tuple(replace(o, line=0) for o in zone.observances))
        for zone in calendar.timezones
    ]


def test_tzc_06_calendar_round_trip_keeps_its_vtimezones() -> None:
    for text in (
        (DATA / "vtimezones.ics").read_text("utf-8"),
        HEADER + NEW_YORK_1967 + "END:VCALENDAR\n",
    ):
        first = parse_ics(text)
        written = format_calendar(first)
        assert _without_lines(parse_ics(written)) == _without_lines(first)
    assert "UNTIL=19730429T070000Z" in format_calendar(
        parse_ics(HEADER + NEW_YORK_1967 + "END:VCALENDAR\n")
    )


def _fixed_zone(tzid: str, offset: str) -> str:
    return (
        f"BEGIN:VTIMEZONE\nTZID:{tzid}\nBEGIN:STANDARD\nDTSTART:20000101T000000\n"
        f"TZOFFSETFROM:{offset}\nTZOFFSETTO:{offset}\nEND:STANDARD\nEND:VTIMEZONE\n"
    )


def _part(uid: str, tzid: str, zone: str = "") -> str:
    event = f"BEGIN:VEVENT\nUID:{uid}\nDTSTART;TZID={tzid}:20260105T100000\nEND:VEVENT\n"
    return HEADER + zone + event + "END:VCALENDAR\n"


def test_ical_07_a_stream_of_two_calendars_reads_back_with_the_zone_of_each() -> None:
    stream = parse_ics(
        _part("a", "Office", _fixed_zone("Office", "+0200"))
        + _part("b", "Office", _fixed_zone("Office", "+0500"))
    )
    written = format_calendar(stream)
    assert written.count("BEGIN:VCALENDAR") == 2
    again = parse_ics(written)
    assert [event.start for event in again] == [
        datetime(2026, 1, 5, 8, tzinfo=UTC),
        datetime(2026, 1, 5, 5, tzinfo=UTC),
    ]
    assert again.prodids == stream.prodids


def test_ical_07_a_zone_of_the_first_calendar_does_not_reach_the_second() -> None:
    stream = parse_ics(
        _part("a", "Europe/Kyiv", _fixed_zone("Europe/Kyiv", "+0500")) + _part("b", "Europe/Kyiv")
    )
    again = parse_ics(format_calendar(stream))
    assert [event.start for event in again] == [
        datetime(2026, 1, 5, 5, tzinfo=UTC),
        datetime(2026, 1, 5, 8, tzinfo=UTC),
    ]


def test_tzc_06_events_are_written_with_the_vtimezones_they_use() -> None:
    first = parse_ics(_part("a", "Office", _fixed_zone("Office", "+0200")))
    second = parse_ics(_part("b", "Kyiv", _fixed_zone("Kyiv", "+0300")))
    written = format_calendar([*first, *second])
    assert written.count("BEGIN:VTIMEZONE") == 2
    again = parse_ics(written)
    assert [event.start for event in again] == [
        datetime(2026, 1, 5, 8, tzinfo=UTC),
        datetime(2026, 1, 5, 7, tzinfo=UTC),
    ]


def test_tzc_01_events_with_two_different_zones_of_one_tzid_are_not_written_together() -> None:
    first = parse_ics(_part("a", "Office", _fixed_zone("Office", "+0200")))
    second = parse_ics(_part("b", "Office", _fixed_zone("Office", "+0500")))
    with pytest.raises(RuleValidationError, match=r"TZC-01"):
        format_calendar([*first, *second])
    again = parse_ics(
        format_calendar([*first, *parse_ics(_part("c", "Office", _fixed_zone("Office", "+0200")))])
    )
    assert [event.uid for event in again] == ["a", "c"]
