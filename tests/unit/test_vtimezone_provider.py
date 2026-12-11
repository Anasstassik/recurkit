from datetime import UTC, datetime, timedelta

import pytest

from recurkit import RecurrenceSet, Rule, TimeZoneError, parse_ics
from recurkit.ical import VTimezoneProvider
from recurkit.timezones import ZoneInfoProvider
from tests.unit.test_ical_vtimezone import HEADER, NEW_YORK_1967
from tests.values import moments

HOUR = timedelta(hours=1)


def test_tzc_05_transitions_follow_the_observance_rules_and_until(
    vtimezones: VTimezoneProvider,
) -> None:
    assert vtimezones.transitions("America/New_York", datetime(2009, 1, 1, tzinfo=UTC))[-2:] == [
        (datetime(2008, 3, 9, 7, tzinfo=UTC), -4 * HOUR),
        (datetime(2008, 11, 2, 6, tzinfo=UTC), -5 * HOUR),
    ]
    old = VTimezoneProvider(parse_ics(HEADER + NEW_YORK_1967 + "END:VCALENDAR\n").timezones)
    changes = old.transitions("America/New_York", datetime(2030, 1, 1, tzinfo=UTC))
    assert changes[0] == (datetime(1967, 4, 30, 7, tzinfo=UTC), -4 * HOUR)
    assert (datetime(1975, 2, 23, 7, tzinfo=UTC), -4 * HOUR) in changes
    assert changes[-1] == (datetime(2006, 10, 29, 6, tzinfo=UTC), -5 * HOUR)
    assert old.utc_offset("America/New_York", datetime(2020, 7, 1, tzinfo=UTC)) == -5 * HOUR


def test_offset_before_the_first_onset_is_its_tzoffsetfrom(vtimezones: VTimezoneProvider) -> None:
    assert vtimezones.utc_offset("Asia/Kolkata", datetime(1940, 1, 1, tzinfo=UTC)) == 6.5 * HOUR
    assert vtimezones.utc_offset("Asia/Kolkata", datetime(1950, 1, 1, tzinfo=UTC)) == 5.5 * HOUR
    assert vtimezones.utc_offset("Australia/Sydney", datetime(2008, 1, 1, tzinfo=UTC)) == 11 * HOUR


def test_far_future_offsets_keep_the_rules_and_reach_year_9999(
    vtimezones: VTimezoneProvider,
) -> None:
    zoneinfo = ZoneInfoProvider()
    for year in (2100, 5000, 9998):
        for month in (1, 4, 7, 10):
            instant = datetime(year, month, 15, 12, tzinfo=UTC)
            for tzid in ("Europe/Kyiv", "America/New_York", "Australia/Lord_Howe"):
                assert vtimezones.utc_offset(tzid, instant) == zoneinfo.utc_offset(tzid, instant)
    assert vtimezones.to_local("Europe/Kyiv", datetime(9999, 12, 31, 20, tzinfo=UTC)).year == 9999


def test_tz_03_and_tz_04_a_zoned_series_runs_on_the_vtimezone_provider(
    vtimezones: VTimezoneProvider,
) -> None:
    rule = Rule.parse(
        "FREQ=DAILY;COUNT=3", dtstart=datetime(2026, 3, 28, 3, 30), tzid="Europe/Kyiv"
    )
    values = moments(RecurrenceSet(rule, provider=vtimezones))
    assert [v.replace(tzinfo=None) for v in values] == [
        datetime(2026, 3, 28, 3, 30),
        datetime(2026, 3, 30, 3, 30),
        datetime(2026, 3, 31, 3, 30),
    ]
    assert [v.utcoffset() for v in values] == [2 * HOUR, 3 * HOUR, 3 * HOUR]
    with pytest.raises(TimeZoneError, match="unknown time zone"):
        RecurrenceSet(
            Rule.parse("FREQ=DAILY", dtstart=datetime(2026, 1, 1), tzid="Europe/Berlin"),
            provider=vtimezones,
        )


def _fixed_zone(tzid: str, offset: str) -> str:
    return (
        f"BEGIN:VTIMEZONE\nTZID:{tzid}\nBEGIN:STANDARD\nDTSTART:19700101T000000\n"
        f"TZOFFSETFROM:{offset}\nTZOFFSETTO:{offset}\nEND:STANDARD\nEND:VTIMEZONE\n"
    )


def _event(uid: str, tzid: str) -> str:
    return (
        f"BEGIN:VEVENT\nUID:{uid}\nDTSTART;TZID={tzid}:20260302T090000\n"
        "DURATION:PT1H\nRRULE:FREQ=DAILY;COUNT=2\nEND:VEVENT\n"
    )


def _offsets(text: str) -> dict[str, list[timedelta | None]]:
    calendar = parse_ics(text)
    return {event.uid: [s.utcoffset() for s in moments(event.starts())] for event in calendar}


def test_tz_04_a_vtimezone_of_the_file_wins_and_other_tzids_use_zoneinfo() -> None:
    text = (
        HEADER
        + _fixed_zone("America/New_York", "+0300")
        + _event("own", "America/New_York")
        + _event("kyiv", "Europe/Kyiv")
        + "END:VCALENDAR\n"
    )
    assert _offsets(text) == {"own": [3 * HOUR, 3 * HOUR], "kyiv": [2 * HOUR, 2 * HOUR]}
    unknown = HEADER + _fixed_zone("Office/Mars", "+0100") + _event("x", "Mars/Base")
    with pytest.raises(TimeZoneError, match="Mars/Base"):
        parse_ics(unknown + "END:VCALENDAR\n")


def test_tz_04_each_vcalendar_resolves_tzids_with_its_own_vtimezones() -> None:
    first = HEADER + _fixed_zone("Office/Here", "+0100") + _event("a", "Office/Here")
    second = HEADER + _fixed_zone("Office/Here", "-0500") + _event("b", "Office/Here")
    text = first + "END:VCALENDAR\n" + second + "END:VCALENDAR\n"
    assert _offsets(text) == {"a": [HOUR, HOUR], "b": [-5 * HOUR, -5 * HOUR]}
    assert len(parse_ics(text).timezones) == 2


def test_tz_04_a_provider_without_fallback_knows_only_its_zones(
    vtimezones: VTimezoneProvider,
) -> None:
    assert not vtimezones.has_zone("Europe/Berlin")
    with pytest.raises(TimeZoneError, match="unknown time zone"):
        vtimezones.utc_offset("Europe/Berlin", datetime(2026, 1, 1, tzinfo=UTC))
    with pytest.raises(TimeZoneError, match="no VTIMEZONE"):
        vtimezones.transitions("Europe/Berlin", datetime(2026, 1, 1, tzinfo=UTC))
    chained = VTimezoneProvider([], fallback=ZoneInfoProvider())
    assert chained.has_zone("Europe/Berlin")
    assert chained.utc_offset("Europe/Berlin", datetime(2026, 7, 1, tzinfo=UTC)) == 2 * HOUR


SHIFTING = "\n".join(
    [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:x",
        "BEGIN:VTIMEZONE",
        "TZID:Lab/Shift",
        "BEGIN:STANDARD",
        "DTSTART:20000101T000000",
        "TZOFFSETFROM:+0100",
        "TZOFFSETTO:+0100",
        "END:STANDARD",
        "BEGIN:DAYLIGHT",
        "DTSTART:20260329T020000",
        "TZOFFSETFROM:+0100",
        "TZOFFSETTO:+0200",
        "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU",
        "END:DAYLIGHT",
        "BEGIN:STANDARD",
        "DTSTART:20261025T030000",
        "TZOFFSETFROM:+0200",
        "TZOFFSETTO:+0100",
        "RDATE:20271031T030000",
        "END:STANDARD",
        "END:VTIMEZONE",
        "END:VCALENDAR",
    ]
)
SECOND = timedelta(seconds=1)


def _shifting() -> VTimezoneProvider:
    return VTimezoneProvider(parse_ics(SHIFTING).timezones)


def test_tzc_05_the_offset_changes_at_the_exact_instant_of_a_rule_onset() -> None:
    zones = _shifting()
    change = datetime(2027, 3, 28, 1, tzinfo=UTC)
    assert zones.utc_offset("Lab/Shift", change - SECOND) == HOUR
    assert zones.utc_offset("Lab/Shift", change) == 2 * HOUR


def test_tzc_05_the_offset_changes_at_the_exact_instant_of_an_rdate_onset() -> None:
    zones = _shifting()
    change = datetime(2027, 10, 31, 1, tzinfo=UTC)
    assert zones.utc_offset("Lab/Shift", change - SECOND) == 2 * HOUR
    assert zones.utc_offset("Lab/Shift", change) == HOUR
    assert zones.utc_offset("Lab/Shift", datetime(2028, 1, 1, tzinfo=UTC)) == HOUR


def test_tzc_05_transitions_include_a_change_that_falls_on_until() -> None:
    zones = _shifting()
    rule_change = datetime(2027, 3, 28, 1, tzinfo=UTC)
    rdate_change = datetime(2027, 10, 31, 1, tzinfo=UTC)
    assert zones.transitions("Lab/Shift", rule_change)[-1] == (rule_change, 2 * HOUR)
    assert zones.transitions("Lab/Shift", rdate_change)[-1] == (rdate_change, HOUR)
    assert zones.transitions("Lab/Shift", rdate_change - SECOND)[-1] == (rule_change, 2 * HOUR)


def test_the_provider_gives_the_vtimezone_of_a_tzid_it_read() -> None:
    zones = _shifting()
    zone = zones.timezone("Lab/Shift")
    assert zone is not None
    assert zone.tzid == "Lab/Shift"
    assert zones.timezone("Europe/Kyiv") is None
