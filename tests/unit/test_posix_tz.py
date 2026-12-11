from datetime import UTC, date, datetime, timedelta

import pytest

from recurkit import TimeZoneError
from recurkit.timezones import FakeProvider, LocalTimeKind, parse_posix_tz
from recurkit.timezones.posix import PosixDate, parse_posix_time


def test_parse_offsets_names_and_default_rules() -> None:
    kyiv = parse_posix_tz("Kyiv", "EET-2EEST,M3.5.0/3,M10.5.0/4")
    assert (kyiv.standard, kyiv.daylight) == (timedelta(hours=2), timedelta(hours=3))
    assert kyiv.switches(2026) == (
        datetime(2026, 3, 29, 1, tzinfo=UTC),
        datetime(2026, 10, 25, 1, tzinfo=UTC),
    )
    india = parse_posix_tz("India", "IST-5:30")
    assert india.offset_at(datetime(2026, 6, 1, tzinfo=UTC)) == timedelta(hours=5, minutes=30)
    quoted = parse_posix_tz("LordHowe", "<+1030>-10:30<+11>-11,M10.1.0,M4.1.0")
    assert quoted.daylight == timedelta(hours=11)
    implicit = parse_posix_tz("X", "AAA3BBB,M3.2.0,M11.1.0")
    assert implicit.daylight == timedelta(hours=-2)
    assert parse_posix_time("-1:02:03") == -timedelta(hours=1, minutes=2, seconds=3)
    assert parse_posix_time("+167") == timedelta(hours=167)


def test_julian_and_zero_based_day_rules() -> None:
    assert PosixDate("J60").in_year(2024) == date(2024, 3, 1)
    assert PosixDate("59").in_year(2024) == date(2024, 2, 29)
    assert PosixDate("M2.5.0").in_year(2026) == date(2026, 2, 22)
    with pytest.raises(TimeZoneError):
        PosixDate("365").in_year(2026)


def test_southern_and_negative_daylight_time() -> None:
    fake = FakeProvider([])
    fake.add_posix("Sydney", "AEST-10AEDT,M10.1.0,M4.1.0/3")
    assert fake.utc_offset("Sydney", datetime(2026, 1, 15, tzinfo=UTC)) == timedelta(hours=11)
    assert fake.utc_offset("Sydney", datetime(2026, 7, 15, tzinfo=UTC)) == timedelta(hours=10)
    fake.add_posix("Dublin", "IST-1GMT0,M10.5.0,M3.5.0/1")
    assert fake.utc_offset("Dublin", datetime(2026, 7, 1, tzinfo=UTC)) == timedelta(hours=1)
    assert fake.utc_offset("Dublin", datetime(2026, 12, 1, tzinfo=UTC)) == timedelta(0)
    assert fake.classify("Dublin", datetime(2026, 10, 25, 1, 30)) is LocalTimeKind.FOLD


@pytest.mark.parametrize("text", ["", "EET", "EET-2EEST,M3.5.0", "123"])
def test_malformed_posix_strings(text: str) -> None:
    with pytest.raises(TimeZoneError):
        parse_posix_tz("Bad", text)


@pytest.mark.parametrize(
    "text",
    [
        "EET-2EEST,M13.5.0,M10.5.0",
        "EET-2EEST,M0.5.0,M10.5.0",
        "EET-2EEST,M3.0.0,M10.5.0",
        "EET-2EEST,M3.6.0,M10.5.0",
        "EET-2EEST,M3.5.7,M10.5.0",
        "EET-2EEST,J0,J300",
        "EET-2EEST,J366,J300",
        "EET-2EEST,400,J300",
        "XXX25",
        "XXX-2:60",
        "EET-2EEST-3:00:60,M3.5.0,M10.5.0",
        "EET-2EEST,M3.5.0/168,M10.5.0",
    ],
)
def test_out_of_range_posix_fields_are_rejected_when_read(text: str) -> None:
    with pytest.raises(TimeZoneError):
        parse_posix_tz("Bad", text)


def test_posix_field_limits_are_accepted() -> None:
    zone = parse_posix_tz("Edge", "XXX24YYY-24,J1/-167,365/167")
    assert (zone.standard, zone.daylight) == (-timedelta(hours=24), timedelta(hours=24))
    assert parse_posix_tz("Edge", "EET-2EEST,M12.5.6,M1.1.0").start == PosixDate("M12.5.6")
    with pytest.raises(TimeZoneError):
        PosixDate("M13.1.0")


SECOND = timedelta(seconds=1)


def test_offsets_change_at_the_exact_instants_of_the_switches() -> None:
    kyiv = parse_posix_tz("Kyiv", "EET-2EEST,M3.5.0/3,M10.5.0/4")
    begin, finish = datetime(2026, 3, 29, 1, tzinfo=UTC), datetime(2026, 10, 25, 1, tzinfo=UTC)
    assert kyiv.offset_at(begin - SECOND) == timedelta(hours=2)
    assert kyiv.offset_at(begin) == timedelta(hours=3)
    assert kyiv.offset_at(finish - SECOND) == timedelta(hours=3)
    assert kyiv.offset_at(finish) == timedelta(hours=2)


def test_southern_offsets_change_at_the_exact_instants_of_the_switches() -> None:
    auckland = parse_posix_tz("Auckland", "NZST-12NZDT,M9.5.0,M4.1.0/3")
    finish, begin = datetime(2026, 4, 4, 14, tzinfo=UTC), datetime(2026, 9, 26, 14, tzinfo=UTC)
    assert auckland.switches(2026) == (begin, finish)
    assert auckland.offset_at(finish - SECOND) == timedelta(hours=13)
    assert auckland.offset_at(finish) == timedelta(hours=12)
    assert auckland.offset_at(begin - SECOND) == timedelta(hours=12)
    assert auckland.offset_at(begin) == timedelta(hours=13)


def test_julian_days_never_count_february_29() -> None:
    assert PosixDate("J59").in_year(2027) == date(2027, 2, 28)
    assert PosixDate("J60").in_year(2027) == date(2027, 3, 1)
    assert PosixDate("J59").in_year(2028) == date(2028, 2, 28)
    assert PosixDate("J365").in_year(2028) == date(2028, 12, 31)
    assert PosixDate("365").in_year(2028) == date(2028, 12, 31)
    assert PosixDate("0").in_year(2027) == date(2027, 1, 1)


def test_minutes_and_seconds_up_to_59_are_read() -> None:
    assert parse_posix_time("1:59:59") == timedelta(hours=1, minutes=59, seconds=59)
    assert parse_posix_time("-0:59") == -timedelta(minutes=59)


def test_posix_dates_and_offsets_use_ascii_digits_only() -> None:
    with pytest.raises(TimeZoneError):
        PosixDate("M٣.5.0")
    with pytest.raises(TimeZoneError):
        parse_posix_tz("Bad", "AAA-2BBB-25,M3.5.0,M10.5.0")
