from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import pytest

from recurkit import RecurrenceSet, Rule, Series, TimeZoneError, parse_ics
from recurkit.calendar_math import WeekOfYear, week_number
from recurkit.timezones import (
    FakeProvider,
    PosixProvider,
    PosixZone,
    TimeZoneProvider,
    ZoneInfoProvider,
)
from tests.conftest import vtimezone_provider


def _posix() -> PosixProvider:
    return PosixProvider({"West": "EST5EDT,M3.2.0,M11.1.0", "East": "JST-9"})


WEST_AND_EAST: list[tuple[Callable[[], TimeZoneProvider], str, str]] = [
    (ZoneInfoProvider, "America/New_York", "Asia/Tokyo"),
    (_posix, "West", "East"),
    (vtimezone_provider, "America/New_York", "Australia/Sydney"),
]
FIRST = datetime.min.replace(tzinfo=UTC)
LAST = datetime.max.replace(tzinfo=UTC)


@pytest.mark.parametrize(("make", "west", "east"), WEST_AND_EAST)
def test_every_provider_gives_an_offset_at_both_ends_and_no_local_time_outside_them(
    make: Callable[[], TimeZoneProvider], west: str, east: str
) -> None:
    provider = make()
    for instant in (FIRST, LAST):
        assert provider.utc_offset(west, instant) < timedelta(0)
        assert provider.utc_offset(east, instant) > timedelta(0)
    assert provider.to_local(west, LAST).year == 9999
    assert provider.to_local(east, FIRST).year == 1
    for tzid, instant in ((west, FIRST), (east, LAST)):
        with pytest.raises(TimeZoneError, match="no instant in years 1 to 9999") as caught:
            provider.to_local(tzid, instant)
        assert caught.value.tzid == tzid


def test_the_fake_provider_follows_the_same_contract() -> None:
    fake = FakeProvider()
    assert fake.utc_offset("Fake/EasternEurope", LAST) == timedelta(hours=2)
    assert fake.to_local("Fake/EasternEurope", FIRST).year == 1
    with pytest.raises(TimeZoneError):
        fake.to_local("Fake/EasternEurope", LAST)


def test_built_values_keep_their_invariants() -> None:
    with pytest.raises(TimeZoneError, match="daylight time needs start and end rules"):
        PosixZone("x", timedelta(hours=2), daylight=timedelta(hours=3))
    rset = RecurrenceSet(Rule.parse("FREQ=DAILY;COUNT=2", dtstart=datetime(2026, 1, 1, 9)))
    with pytest.raises(AttributeError, match="cannot be changed"):
        rset.rdates = (datetime(2026, 1, 5, 9),)
    (master,) = parse_ics(
        "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:x\nBEGIN:VEVENT\nUID:a\n"
        "DTSTART:20260105T090000Z\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    series = Series.from_event(master)
    with pytest.raises(AttributeError):
        series.master = master  # type: ignore[misc]
    numbering = week_number(date(2027, 1, 1))
    assert numbering == WeekOfYear(year=2026, week=53, weeks_in_year=53)
