from datetime import UTC, datetime, timedelta
from itertools import islice

import pytest

from recurkit import RecurrenceSet, Rule, TimeZoneError
from recurkit.expand import after, between, occurrences
from recurkit.timezones import LocalTimeKind, ZoneInfoProvider
from tests.values import moments, walls


def test_fast_path_counts_weeks_from_wkst_sunday() -> None:
    rule = Rule.parse(
        "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE,SU;WKST=SU", dtstart=datetime(2026, 1, 4, 9)
    )
    walked = [value for value in islice(occurrences(rule), 30) if value >= datetime(2026, 3, 1)]
    window = list(between(rule, datetime(2026, 3, 1), datetime(2026, 3, 20)))
    assert window == [value for value in walked if value <= datetime(2026, 3, 20)]
    assert [value.day for value in window] == [1, 2, 4, 15, 16, 18]
    assert after(rule, datetime(2026, 3, 5)) == datetime(2026, 3, 15, 9)


def test_value_in_a_dst_gap_does_not_hide_later_values_of_its_period() -> None:
    rule = Rule.parse(
        "FREQ=MONTHLY;BYMONTHDAY=29,30,31", datetime(2026, 3, 1, 3, 30), "Europe/Kyiv"
    )
    rset = RecurrenceSet(rule)
    march = moments(
        rset.between(datetime(2026, 3, 1, tzinfo=UTC), datetime(2026, 4, 1, tzinfo=UTC))
    )
    assert walls(march) == [
        datetime(2026, 3, 30, 3, 30),
        datetime(2026, 3, 31, 3, 30),
    ]
    assert all(value.utcoffset() == timedelta(hours=3) for value in march)


def test_resolve_keeps_the_requested_wall_time_of_a_gap() -> None:
    provider = ZoneInfoProvider()
    resolved = provider.resolve("Europe/Kyiv", datetime(2026, 3, 29, 3, 30))
    assert resolved.kind is LocalTimeKind.GAP
    assert resolved.requested == datetime(2026, 3, 29, 3, 30)
    assert resolved.instant == datetime(2026, 3, 29, 1, 30, tzinfo=UTC)
    assert resolved.instant.tzinfo is UTC
    assert resolved.offset == timedelta(hours=3)


def test_provider_names_the_kind_of_datetime_it_expects() -> None:
    provider = ZoneInfoProvider()
    with pytest.raises(TimeZoneError) as naive:
        provider.utc_offset("Europe/Kyiv", datetime(2026, 1, 1))
    assert str(naive.value) == "an instant must be an aware datetime"
    with pytest.raises(TimeZoneError) as aware:
        provider.local_offsets("Europe/Kyiv", datetime(2026, 1, 1, tzinfo=UTC))
    assert str(aware.value) == "a local time must be a naive datetime"
    with pytest.raises(TimeZoneError) as unknown:
        provider.utc_offset("Mars/Olympus", datetime(2026, 1, 1, tzinfo=UTC))
    assert (unknown.value.message, unknown.value.tzid) == ("unknown time zone", "Mars/Olympus")
