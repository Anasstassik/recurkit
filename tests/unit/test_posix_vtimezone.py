from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from recurkit import TimeZoneError, parse_ics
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
