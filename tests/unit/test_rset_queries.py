from datetime import UTC, date, datetime, timedelta

from recurkit import RecurrenceSet, Rule
from recurkit.timezones import FakeProvider
from tests.values import moment, moments

FAKE = FakeProvider()
EE = "Fake/EasternEurope"


def _wall(value: date | None) -> datetime:
    return moment(value).replace(tzinfo=None)


def test_between_merges_rdates_and_skips_exdates_in_window() -> None:
    rule = Rule.parse("FREQ=WEEKLY;BYDAY=MO,TH", dtstart=datetime(2026, 11, 16, 10), tzid=EE)
    rset = RecurrenceSet(
        rule,
        rdates=[datetime(2026, 11, 21, 12), datetime(2030, 1, 1, 9)],
        exdates=[datetime(2026, 11, 23, 10)],
        provider=FAKE,
    )
    window = [
        _wall(v) for v in rset.between(datetime(2026, 11, 19, 10), datetime(2026, 11, 30, 10))
    ]
    assert window == [
        datetime(2026, 11, 19, 10),
        datetime(2026, 11, 21, 12),
        datetime(2026, 11, 26, 10),
        datetime(2026, 11, 30, 10),
    ]
    exclusive = rset.between(
        datetime(2026, 11, 19, 10), datetime(2026, 11, 30, 10), inclusive=False
    )
    assert len(list(exclusive)) == 2
    far = list(rset.between(datetime(2029, 12, 31), datetime(2030, 1, 1, 23)))
    assert [_wall(v) for v in far] == [datetime(2029, 12, 31, 10), datetime(2030, 1, 1, 9)]


def test_after_and_before_across_a_dst_switch() -> None:
    rule = Rule.parse("FREQ=DAILY", dtstart=datetime(2026, 10, 20, 3, 30), tzid=EE)
    rset = RecurrenceSet(rule, provider=FAKE)
    first_fold = rset.after(datetime(2026, 10, 25, 0, 0, tzinfo=UTC))
    assert first_fold is not None and _wall(first_fold) == datetime(2026, 10, 25, 3, 30)
    following = rset.after(datetime(2026, 10, 25, 1, 0, tzinfo=UTC))
    assert following is not None and _wall(following) == datetime(2026, 10, 26, 3, 30)
    previous = rset.before(datetime(2026, 10, 22, 3, 30))
    assert previous is not None and _wall(previous) == datetime(2026, 10, 21, 3, 30)
    assert rset.before(datetime(2026, 10, 20, 3, 30)) is None
    assert rset.after(datetime(2026, 10, 22, 3, 30), inclusive=True) == rset.coerce(
        datetime(2026, 10, 22, 3, 30)
    )


def test_bounds_of_every_kind_are_coerced() -> None:
    floating = RecurrenceSet(Rule.parse("FREQ=DAILY;COUNT=5", dtstart=datetime(2026, 1, 1, 9)))
    assert list(floating.between(date(2026, 1, 2), date(2026, 1, 3))) == [datetime(2026, 1, 2, 9)]
    all_day = RecurrenceSet(Rule.parse("FREQ=DAILY;COUNT=5", dtstart=date(2026, 1, 1)))
    assert all_day.after(datetime(2026, 1, 1, 18)) == date(2026, 1, 2)
    utc = RecurrenceSet(Rule.parse("FREQ=DAILY", dtstart=datetime(2026, 1, 1, 9, tzinfo=UTC)))
    assert utc.after(datetime(2026, 1, 1, 9, tzinfo=UTC)) == datetime(2026, 1, 2, 9, tzinfo=UTC)
    zoned = RecurrenceSet(
        Rule.parse("FREQ=DAILY", dtstart=datetime(2026, 1, 1, 9), tzid=EE), provider=FAKE
    )
    hit = zoned.after(date(2026, 1, 3))
    assert moment(hit).utcoffset() == timedelta(hours=2)
    assert _wall(hit) == datetime(2026, 1, 3, 9)


def _walk_before(values: list[datetime], bound: datetime, inclusive: bool) -> datetime | None:
    below = [v for v in values if v < bound or (inclusive and v == bound)]
    return below[-1] if below else None


def test_before_with_growing_windows_equals_a_walk() -> None:
    rule = Rule.parse(
        "FREQ=YEARLY;INTERVAL=4;BYMONTH=2;BYMONTHDAY=29", dtstart=datetime(1904, 2, 29, 9)
    )
    early = datetime(1890, 5, 1, 12)
    rset = RecurrenceSet(rule, rdates=[early], exdates=[datetime(2024, 2, 29, 9)])
    values = moments(rset.between(early, datetime(2100, 1, 1)))
    bounds = [early, datetime(1904, 2, 29, 9), datetime(1990, 1, 1), datetime(2024, 2, 29, 9)]
    bounds += [datetime(2030, 1, 1), datetime(1800, 1, 1)]
    for bound in bounds:
        for inclusive in (False, True):
            expected = _walk_before(values, bound, inclusive)
            assert rset.before(bound, inclusive=inclusive) == expected, (bound, inclusive)
    counted = RecurrenceSet(Rule.parse("FREQ=DAILY;COUNT=5", dtstart=datetime(2026, 1, 1, 9)))
    assert counted.before(datetime(2027, 1, 1)) == datetime(2026, 1, 5, 9)
    assert counted.before(datetime(2026, 1, 3, 9), inclusive=True) == datetime(2026, 1, 3, 9)


def test_before_sees_rdates_and_skips_exdates() -> None:
    rset = RecurrenceSet(
        Rule.parse("FREQ=DAILY;COUNT=5", dtstart=datetime(2026, 1, 1, 9)),
        rdates=[datetime(2026, 1, 3, 12)],
        exdates=[datetime(2026, 1, 4, 9)],
    )
    assert rset.before(datetime(2026, 1, 5)) == datetime(2026, 1, 3, 12)
    infinite = RecurrenceSet(
        Rule.parse("FREQ=DAILY", dtstart=datetime(2026, 1, 1, 9)),
        rdates=[datetime(2026, 1, 3, 12)],
        exdates=[datetime(2026, 1, 4, 9)],
    )
    assert infinite.before(datetime(2026, 1, 5)) == datetime(2026, 1, 3, 12)


def test_window_query_stops_at_until() -> None:
    rule = Rule.parse("FREQ=DAILY;UNTIL=20260103T090000", dtstart=datetime(2026, 1, 1, 9))
    window = list(RecurrenceSet(rule).between(datetime(2026, 1, 2), datetime(2026, 1, 10)))
    assert window == [datetime(2026, 1, 2, 9), datetime(2026, 1, 3, 9)]


def test_local_window_margin_keeps_a_summer_value_before_a_dst_fold() -> None:
    rule = Rule.parse(
        "FREQ=DAILY;COUNT=10", dtstart=datetime(2026, 10, 20, 2, 30), tzid="Europe/Berlin"
    )
    rset = RecurrenceSet(rule)
    start, end = datetime(2026, 10, 24, 22, tzinfo=UTC), datetime(2026, 10, 25, 1, 10, tzinfo=UTC)
    walk = [v for v in rset if start <= v <= end]
    assert [v.isoformat() for v in walk] == ["2026-10-25T02:30:00+02:00"]
    assert list(rset.between(start, end)) == walk


def test_before_finds_the_last_rdate_after_until() -> None:
    rule = Rule.parse("FREQ=DAILY;UNTIL=20260110T090000", dtstart=datetime(2026, 1, 1, 9))
    rdates = [datetime(2026, 3, 1, 9), datetime(2026, 6, 1, 9)]
    rset = RecurrenceSet(rule, rdates)
    assert rset.before(datetime(2030, 1, 1)) == datetime(2026, 6, 1, 9)
    assert rset.before(datetime(2026, 5, 1)) == datetime(2026, 3, 1, 9)
    assert rset.before(datetime(2026, 2, 1)) == datetime(2026, 1, 10, 9)


def test_tz_02_a_dtstart_moved_out_of_the_gap_counts_against_a_utc_until() -> None:
    gap = datetime(2026, 3, 29, 3, 30)
    moved = datetime(2026, 3, 29, 1, 30, tzinfo=UTC)
    on_until = Rule.parse("FREQ=DAILY;UNTIL=20260329T013000Z", dtstart=gap, tzid="Europe/Kyiv")
    assert moments(RecurrenceSet(on_until)) == [moved]
    early = Rule.parse("FREQ=DAILY;UNTIL=20260329T011500Z", dtstart=gap, tzid="Europe/Kyiv")
    assert moments(RecurrenceSet(early)) == []


def test_tz_02_a_rule_with_no_values_and_a_dtstart_in_a_gap_is_empty() -> None:
    rule = Rule.parse(
        "FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30",
        dtstart=datetime(2026, 3, 29, 3, 30),
        tzid="Europe/Kyiv",
    )
    assert list(RecurrenceSet(rule)) == []
