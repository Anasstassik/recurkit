import threading
import tracemalloc
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from itertools import islice

import pytest

from recurkit import RecurrenceSet, Rule, parse_ics
from recurkit.expand import (
    ExpandedPeriods,
    WorkLimitExceeded,
    after,
    before,
    between,
    count_expanded_periods,
    occurrences,
)
from recurkit.ical import VTimezoneProvider, vtimezone_from_posix
from recurkit.timezones import FakeProvider, parse_posix_tz

pytestmark = pytest.mark.perf


@pytest.fixture
def periods() -> Iterator[ExpandedPeriods]:
    with count_expanded_periods() as counter:
        yield counter


def test_first_values_of_an_infinite_rule_need_little_memory() -> None:
    rule = Rule.parse("FREQ=DAILY;BYMONTH=1,7", datetime(2000, 1, 1, 9))
    tracemalloc.start()
    try:
        first = list(islice(occurrences(rule), 10))
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(first) == 10
    assert peak < 64 * 1024


@pytest.mark.parametrize(
    ("text", "max_periods"),
    [
        ("FREQ=DAILY", 32),
        ("FREQ=WEEKLY;BYDAY=MO,FR", 6),
        ("FREQ=MONTHLY;BYDAY=-1FR", 2),
        ("FREQ=DAILY;BYMONTH=6;BYDAY=SA", 32),
        ("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29", 2),
    ],
)
def test_window_query_far_from_dtstart_expands_only_the_window(
    periods: ExpandedPeriods, text: str, max_periods: int
) -> None:
    rule = Rule.parse(text, datetime(1900, 1, 1, 9))
    found = list(between(rule, datetime(2026, 6, 1), datetime(2026, 7, 1)))
    assert 1 <= periods.count <= max_periods
    assert all(datetime(2026, 6, 1) <= value <= datetime(2026, 7, 1) for value in found)


def test_zoned_set_window_query_far_from_dtstart(periods: ExpandedPeriods) -> None:
    rule = Rule.parse("FREQ=DAILY", datetime(2000, 3, 1, 3, 30), "Fake/EasternEurope")
    rset = RecurrenceSet(rule, provider=FakeProvider())
    window = list(rset.between(datetime(2026, 3, 1), datetime(2026, 4, 1)))
    assert 1 <= periods.count <= 34
    assert len(window) == 30


def test_counter_sees_the_walk_from_dtstart_and_nests() -> None:
    rule = Rule.parse("FREQ=DAILY;COUNT=10", datetime(2026, 1, 1, 9))
    with count_expanded_periods() as outer:
        list(occurrences(rule))
        with count_expanded_periods() as inner:
            assert before(rule, datetime(2026, 1, 4)) == datetime(2026, 1, 3, 9)
    assert inner.count == 4
    assert outer.count == 10 + 4
    list(occurrences(rule))
    assert outer.count == 14


def test_before_far_from_dtstart_expands_only_nearby_periods(periods: ExpandedPeriods) -> None:
    rset = RecurrenceSet(Rule.parse("FREQ=DAILY", datetime(1900, 1, 1, 9)))
    assert rset.before(datetime(2026, 6, 15)) == datetime(2026, 6, 14, 9)
    assert periods.count <= 32


@pytest.mark.parametrize("bound", [datetime(3000, 1, 1), datetime(9999, 12, 31)])
def test_before_far_after_until_expands_only_periods_near_until(
    periods: ExpandedPeriods, bound: datetime
) -> None:
    rule = Rule.parse("FREQ=DAILY;UNTIL=20260614T090000", datetime(1900, 1, 1, 9))
    assert RecurrenceSet(rule).before(bound) == datetime(2026, 6, 14, 9)
    assert periods.count <= 32
    periods.count = 0
    assert before(rule, bound) == datetime(2026, 6, 14, 9)
    assert periods.count <= 32


def test_set_before_far_after_until_reaches_a_later_rdate(periods: ExpandedPeriods) -> None:
    rule = Rule.parse("FREQ=DAILY;UNTIL=20260614T090000", datetime(1900, 1, 1, 9))
    rset = RecurrenceSet(rule, rdates=[datetime(2030, 1, 1, 9)])
    assert rset.before(datetime(3000, 1, 1)) == datetime(2030, 1, 1, 9)
    assert rset.before(datetime(2029, 1, 1)) == datetime(2026, 6, 14, 9)
    assert periods.count <= 32


def test_zoned_set_before_far_after_until(periods: ExpandedPeriods) -> None:
    rule = Rule.parse(
        "FREQ=DAILY;UNTIL=20260614T060000Z", datetime(1900, 1, 1, 9), "Fake/EasternEurope"
    )
    rset = RecurrenceSet(rule, provider=FakeProvider())
    found = rset.before(datetime(3000, 1, 1, tzinfo=UTC))
    assert isinstance(found, datetime)
    assert found.astimezone(UTC) == datetime(2026, 6, 14, 6, tzinfo=UTC)
    assert periods.count <= 34


@pytest.mark.parametrize(
    ("text", "bound", "last"),
    [
        ("FREQ=SECONDLY;BYMONTH=1", datetime(2026, 7, 1), datetime(2026, 1, 31, 23, 59, 59)),
        ("FREQ=MINUTELY;BYMONTH=2,3", datetime(2026, 12, 31), datetime(2026, 3, 31, 23, 59)),
        ("FREQ=HOURLY;BYMONTH=1,7;BYDAY=MO", datetime(2026, 6, 30), datetime(2026, 1, 26, 23)),
    ],
)
def test_sub_daily_before_after_months_without_values_stays_within_budget(
    periods: ExpandedPeriods, text: str, bound: datetime, last: datetime
) -> None:
    rule = Rule.parse(text, datetime(2026, 1, 1))
    assert before(rule, bound) == last
    assert periods.count <= 64
    periods.count = 0
    assert RecurrenceSet(rule).before(bound) == last
    assert periods.count <= 64


def test_periods_skipped_on_the_way_to_an_allowed_month_count_as_work(
    periods: ExpandedPeriods,
) -> None:
    rule = Rule.parse("FREQ=DAILY;BYMONTH=6", datetime(2026, 1, 1, 9))
    assert after(rule, datetime(2026, 1, 10)) == datetime(2026, 6, 1, 9)
    assert periods.count == 2


def test_monthly_interval_that_never_lands_on_by_month_gives_nothing_at_once(
    periods: ExpandedPeriods,
) -> None:
    text = (
        "FREQ=MONTHLY;INTERVAL=4;BYMONTH=5,10,12;BYHOUR=22;BYMINUTE=10,44,50,53;BYSECOND=16,21,32"
    )
    rule = Rule.parse(text, datetime(4, 3, 17, 13, 0, 24))
    assert after(rule, datetime(4, 3, 17)) is None
    assert before(rule, datetime(9999, 1, 1)) is None
    assert list(RecurrenceSet(rule)) == []
    assert periods.count == 0


def _work(query: Callable[[], object]) -> int:
    with count_expanded_periods() as counter:
        query()
    return counter.count


@pytest.mark.parametrize(
    ("text", "start", "last"),
    [
        ("FREQ=DAILY;UNTIL=20260614T090000", datetime(1900, 1, 1, 9), datetime(2026, 6, 14, 9)),
        ("FREQ=SECONDLY;BYMONTH=1", datetime(2026, 1, 1), datetime(2026, 1, 31, 23, 59, 59)),
        ("FREQ=WEEKLY;BYDAY=MO;BYMONTH=3", datetime(2000, 1, 3, 9), datetime(2026, 3, 30, 9)),
        ("FREQ=HOURLY;INTERVAL=5;BYMONTH=2", datetime(2026, 1, 1), datetime(2026, 2, 28, 23)),
    ],
)
def test_before_work_grows_slowly_when_the_distance_to_the_bound_doubles(
    text: str, start: datetime, last: datetime
) -> None:
    rule = Rule.parse(text, start)
    gap = timedelta(days=150)
    single = _work(lambda: before(rule, last + gap))
    double = _work(lambda: before(rule, last + 2 * gap))
    assert before(rule, last + 2 * gap) == last
    assert double <= single + 8


@pytest.mark.parametrize(
    ("text", "max_periods"),
    [
        ("FREQ=DAILY", 16),
        ("FREQ=WEEKLY;BYDAY=MO,FR", 6),
        ("FREQ=MONTHLY;BYDAY=-1FR", 8),
        ("FREQ=YEARLY;INTERVAL=4;BYMONTH=11;BYDAY=TU;BYMONTHDAY=2,3,4,5,6,7,8", 4),
    ],
)
def test_before_and_after_far_from_dtstart_stay_within_budget(
    periods: ExpandedPeriods, text: str, max_periods: int
) -> None:
    rule = Rule.parse(text, datetime(1900, 1, 1, 9))
    rset = RecurrenceSet(
        Rule.parse(text, datetime(1900, 1, 1, 9), "Fake/EasternEurope"), provider=FakeProvider()
    )
    moment = datetime(2026, 6, 15)
    for query in (before, after):
        periods.count = 0
        assert query(rule, moment) is not None
        assert periods.count <= max_periods, query.__name__
    for method in (rset.before, rset.after):
        periods.count = 0
        assert method(moment) is not None
        assert periods.count <= max_periods + 2, method.__name__


@pytest.mark.parametrize(
    ("text", "max_periods"),
    [
        ("FREQ=SECONDLY", 70),
        ("FREQ=MINUTELY;INTERVAL=7", 20),
        ("FREQ=HOURLY;BYDAY=SA;BYHOUR=9,17", 60),
        ("FREQ=SECONDLY;BYMINUTE=0;BYSECOND=0,30", 200),
    ],
)
def test_sub_daily_queries_far_from_dtstart_stay_within_budget(
    periods: ExpandedPeriods, text: str, max_periods: int
) -> None:
    moment = datetime(2026, 6, 15, 12, 0, 1)
    rule = Rule.parse(text, datetime(2000, 1, 1, 9))
    zoned = RecurrenceSet(
        Rule.parse(text, datetime(2000, 1, 1, 9), "Fake/EasternEurope"), provider=FakeProvider()
    )
    for query in (before, after):
        periods.count = 0
        assert query(rule, moment) is not None
        assert periods.count <= max_periods, query.__name__
    for method in (zoned.before, zoned.after):
        periods.count = 0
        assert method(moment) is not None
        assert periods.count <= max_periods, method.__name__
    periods.count = 0
    assert len(list(islice(between(rule, moment, moment + timedelta(days=8)), 2))) == 2
    assert periods.count <= max_periods


@pytest.mark.parametrize(
    "text",
    [
        "FREQ=SECONDLY;BYSECOND=0",
        "FREQ=MINUTELY;BYMINUTE=0",
        "FREQ=SECONDLY;BYMINUTE=0;BYSECOND=0",
        "FREQ=HOURLY;BYHOUR=0",
        "FREQ=SECONDLY;BYHOUR=23;BYMINUTE=59;BYSECOND=58,59",
    ],
)
def test_sub_daily_by_parts_skip_straight_to_the_next_allowed_value(
    periods: ExpandedPeriods, text: str
) -> None:
    start = datetime(2000, 1, 1)
    rset = RecurrenceSet(Rule.parse(text, start))
    values = list(islice(rset.between(start, start + timedelta(days=366)), 20))
    assert len(values) == 20
    assert periods.count <= 3 * len(values)


@pytest.mark.parametrize(
    "text",
    [
        "FREQ=SECONDLY;INTERVAL=2;BYSECOND=1",
        "FREQ=MINUTELY;INTERVAL=2;BYMINUTE=1",
        "FREQ=HOURLY;INTERVAL=2;BYHOUR=1",
        "FREQ=MINUTELY;INTERVAL=60;BYMINUTE=30",
        "FREQ=HOURLY;INTERVAL=24;BYHOUR=5",
        "FREQ=SECONDLY;INTERVAL=3600;BYMINUTE=1",
        "FREQ=SECONDLY;BYMONTHDAY=1;BYSETPOS=190",
        "FREQ=MINUTELY;BYSECOND=0,30;BYSETPOS=3",
        "FREQ=HOURLY;BYMINUTE=0;BYSETPOS=-2",
    ],
)
def test_sub_daily_times_the_interval_never_reaches_give_no_values_without_work(
    periods: ExpandedPeriods, text: str
) -> None:
    start = datetime(2000, 1, 1)
    rule = Rule.parse(text, start)
    assert list(RecurrenceSet(rule).between(start, start + timedelta(days=366))) == []
    assert after(rule, datetime(2026, 6, 15)) is None
    assert before(rule, datetime(2026, 6, 15)) is None
    assert periods.count == 0


def _dense_zone_calendar(freq: str) -> str:
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:x",
            "BEGIN:VTIMEZONE",
            "TZID:Office/Here",
            "BEGIN:STANDARD",
            "DTSTART:20250101T000000",
            f"RRULE:FREQ={freq}",
            "TZOFFSETFROM:+0100",
            "TZOFFSETTO:+0100",
            "END:STANDARD",
            "END:VTIMEZONE",
            "BEGIN:VEVENT",
            "UID:a",
            "DTSTART;TZID=Office/Here:20260105T090000",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
    )


@pytest.mark.parametrize("freq", ["MINUTELY", "SECONDLY", "HOURLY;INTERVAL=7"])
def test_a_dense_observance_rule_costs_bounded_work(freq: str) -> None:
    with count_expanded_periods(limit=10_000):
        (event,) = parse_ics(_dense_zone_calendar(freq))
    assert event.start == datetime(2026, 1, 5, 8, tzinfo=UTC)


def _periods_for_yearly_offsets(years: int) -> int:
    zone = vtimezone_from_posix(parse_posix_tz("America/New_York", "EST5EDT,M3.2.0,M11.1.0"))
    provider = VTimezoneProvider([zone])
    with count_expanded_periods() as periods:
        for year in range(1970, 1970 + years):
            provider.utc_offset("America/New_York", datetime(year, 7, 1, tzinfo=UTC))
    return periods.count


def test_offsets_asked_year_after_year_cost_work_linear_in_the_years() -> None:
    assert _periods_for_yearly_offsets(400) <= 2.5 * _periods_for_yearly_offsets(200)


def test_a_limit_stops_the_work_inside_the_call() -> None:
    rule = Rule.parse("FREQ=DAILY", datetime(2026, 1, 1))
    with pytest.raises(WorkLimitExceeded) as stopped, count_expanded_periods(limit=1000) as periods:
        list(islice(occurrences(rule), 5000))
    assert (stopped.value.limit, periods.count) == (1000, 1001)


def test_each_thread_counts_only_its_own_work() -> None:
    rule = Rule.parse("FREQ=DAILY", datetime(2026, 1, 1))
    seen: list[int] = []

    def other() -> None:
        with count_expanded_periods() as theirs:
            list(islice(occurrences(rule), 50))
        seen.append(theirs.count)

    with count_expanded_periods() as ours:
        worker = threading.Thread(target=other)
        worker.start()
        worker.join()
        list(islice(occurrences(rule), 5))
    assert seen[0] >= 50
    assert ours.count < 50


@pytest.mark.parametrize(
    ("text", "max_periods"),
    [
        ("FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30", 12_000),
        ("FREQ=HOURLY;BYMONTH=2;BYMONTHDAY=30", 12_000),
        ("FREQ=MONTHLY;BYMONTH=2,4;BYMONTHDAY=31", 1_700),
        ("FREQ=YEARLY;BYMONTH=4;BYMONTHDAY=31", 401),
    ],
)
def test_a_rule_without_values_stops_after_one_gregorian_cycle(
    periods: ExpandedPeriods, text: str, max_periods: int
) -> None:
    rule = Rule.parse(text, datetime(2000, 1, 1, 9))
    assert next(occurrences(rule), None) is None
    assert periods.count <= max_periods
    periods.count = 0
    assert after(rule, datetime(2026, 1, 1)) is None
    assert periods.count <= max_periods


@pytest.mark.parametrize(
    ("start", "expected", "work"),
    [
        (datetime(2000, 1, 1, 9), [datetime(2000, 2, 29, 9), datetime(2400, 2, 29, 9)], 10),
        (datetime(2001, 1, 1, 9), [], 8),
    ],
)
def test_the_cycle_counts_steps_of_the_interval(
    periods: ExpandedPeriods, start: datetime, expected: list[datetime], work: int
) -> None:
    rule = Rule.parse("FREQ=YEARLY;INTERVAL=100;BYMONTH=2;BYMONTHDAY=29", start)
    assert list(islice(occurrences(rule), 2)) == expected
    assert after(rule, datetime(2000, 3, 1)) == (expected[1] if expected else None)
    assert periods.count == work


def test_a_sub_daily_rule_limited_to_one_month_jumps_to_that_month(
    periods: ExpandedPeriods,
) -> None:
    rule = Rule.parse("FREQ=SECONDLY;BYMONTH=2", datetime(2026, 1, 1))
    assert after(rule, datetime(2026, 3, 1)) == datetime(2027, 2, 1)
    assert periods.count <= 4
    periods.count = 0
    assert before(rule, datetime(2026, 12, 1)) == datetime(2026, 2, 28, 23, 59, 59)
    assert periods.count <= 64
