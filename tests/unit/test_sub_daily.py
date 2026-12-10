from datetime import UTC, date, datetime, timedelta
from itertools import islice

import pytest
from dateutil.rrule import rrulestr

from recurkit import Frequency, RecurrenceSet, Rule, RuleValidationError, describe
from recurkit.expand import after, before, between, count_expanded_periods, occurrences, subdaily
from tests.values import moments

START = datetime(2026, 1, 5, 9, 7, 3)


def _texts(text: str, n: int = 4, start: datetime = START) -> list[str]:
    return [f"{v:%m-%d %H:%M:%S}" for v in islice(occurrences(Rule.parse(text, dtstart=start)), n)]


def test_rrule_30_sub_daily_frequencies_parse_and_write_back() -> None:
    for freq in ("HOURLY", "MINUTELY", "SECONDLY"):
        rule = Rule.parse(f"FREQ={freq};INTERVAL=2", dtstart=START)
        assert rule.freq is Frequency(freq)
        assert rule.to_text() == f"FREQ={freq};INTERVAL=2"
    with pytest.raises(RuleValidationError, match="RRULE-28"):
        Rule.parse("FREQ=HOURLY", dtstart=date(2026, 1, 5))


def test_rrule_30_time_parts_expand_finer_and_limit_coarser_units() -> None:
    assert _texts("FREQ=HOURLY;INTERVAL=3;BYMINUTE=0,30") == [
        "01-05 09:30:03",
        "01-05 12:00:03",
        "01-05 12:30:03",
        "01-05 15:00:03",
    ]
    assert _texts("FREQ=MINUTELY;BYHOUR=10;BYSECOND=0,30", 3) == [
        "01-05 10:00:00",
        "01-05 10:00:30",
        "01-05 10:01:00",
    ]
    assert _texts("FREQ=SECONDLY;INTERVAL=20;BYMINUTE=8", 3) == [
        "01-05 09:08:03",
        "01-05 09:08:23",
        "01-05 09:08:43",
    ]


def test_rrule_30_day_parts_limit_and_skip_whole_days() -> None:
    rule = Rule.parse("FREQ=MINUTELY;INTERVAL=15;BYDAY=SA;BYHOUR=8", dtstart=START)
    with count_expanded_periods() as work:
        values = list(islice(occurrences(rule), 5))
    assert [f"{v:%a %H:%M}" for v in values] == [
        "Sat 08:07",
        "Sat 08:22",
        "Sat 08:37",
        "Sat 08:52",
        "Sat 08:07",
    ]
    assert values[4] - values[0] == timedelta(days=7)
    assert work.count < 200


def test_rrule_22_bysetpos_picks_within_one_hour() -> None:
    assert _texts("FREQ=HOURLY;BYMINUTE=0,15,30,45;BYSETPOS=-1;COUNT=3") == [
        "01-05 09:45:03",
        "01-05 10:45:03",
        "01-05 11:45:03",
    ]


def test_window_queries_jump_to_the_window_of_a_sub_daily_rule() -> None:
    rule = Rule.parse("FREQ=MINUTELY;INTERVAL=7", dtstart=START)
    low = datetime(2027, 3, 1, 12)
    with count_expanded_periods() as work:
        window = list(between(rule, low, low + timedelta(minutes=21)))
    assert window == [
        datetime(2027, 3, 1, 12, 2, 3),
        datetime(2027, 3, 1, 12, 9, 3),
        datetime(2027, 3, 1, 12, 16, 3),
    ]
    assert work.count < 10
    assert after(rule, low) == window[0]


def test_utc_and_zoned_sub_daily_series() -> None:
    utc = Rule.parse("FREQ=HOURLY;COUNT=2", dtstart=START.replace(tzinfo=UTC))
    assert [v.utcoffset() for v in moments(RecurrenceSet(utc))] == [timedelta(0), timedelta(0)]
    zoned = Rule.parse("FREQ=HOURLY;INTERVAL=12;COUNT=2", dtstart=START, tzid="Europe/Kyiv")
    assert [f"{v:%H:%M}" for v in RecurrenceSet(zoned)] == ["09:07", "21:07"]


def test_sub_daily_rules_are_described() -> None:
    rule = Rule.parse("FREQ=MINUTELY;INTERVAL=20;BYHOUR=9,10", dtstart=datetime(2026, 1, 5, 9))
    assert describe(rule) == "every 20 minutes in hours 9 and 10 from 09:00"
    assert describe(Rule.parse("FREQ=HOURLY", dtstart=START)) == "hourly from 09:07:03"


def test_utc_sub_daily_series_skips_the_days_that_byday_excludes() -> None:
    utc = Rule.parse("FREQ=HOURLY;BYDAY=MO;COUNT=3", dtstart=datetime(2026, 1, 1, 9, tzinfo=UTC))
    assert moments(RecurrenceSet(utc)) == [
        datetime(2026, 1, 5, 0, tzinfo=UTC),
        datetime(2026, 1, 5, 1, tzinfo=UTC),
        datetime(2026, 1, 5, 2, tzinfo=UTC),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "FREQ=MINUTELY;INTERVAL=30;BYMONTH=2",
        "FREQ=SECONDLY;INTERVAL=45;BYMONTHDAY=3",
        "FREQ=HOURLY;BYYEARDAY=10",
    ],
)
def test_utc_sub_daily_queries_match_the_same_rule_in_floating_time(text: str) -> None:
    floating = Rule.parse(text, dtstart=datetime(2026, 1, 1, 9, 10))
    utc = Rule.parse(text, dtstart=datetime(2026, 1, 1, 9, 10, tzinfo=UTC))
    low, high = datetime(2026, 1, 2), datetime(2026, 2, 3, 12)
    expected = [v.replace(tzinfo=UTC) for v in moments(between(floating, low, high))]
    assert expected
    assert moments(between(utc, low.replace(tzinfo=UTC), high.replace(tzinfo=UTC))) == expected
    assert after(utc, low.replace(tzinfo=UTC)) == expected[0]
    assert before(utc, high.replace(tzinfo=UTC), inclusive=True) == expected[-1]


def test_utc_sub_daily_rule_stops_at_the_last_day_of_the_calendar() -> None:
    rule = Rule.parse(
        "FREQ=HOURLY;INTERVAL=7;BYDAY=FR", dtstart=datetime(9999, 12, 30, 20, tzinfo=UTC)
    )
    assert moments(occurrences(rule)) == [
        datetime(9999, 12, 31, 3, tzinfo=UTC),
        datetime(9999, 12, 31, 10, tzinfo=UTC),
        datetime(9999, 12, 31, 17, tzinfo=UTC),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "FREQ=HOURLY;INTERVAL=5;BYMONTH=3",
        "FREQ=MINUTELY;INTERVAL=7;BYMONTH=2,12",
        "FREQ=SECONDLY;INTERVAL=11;BYMONTH=1",
    ],
)
def test_sub_daily_values_after_months_without_values_keep_the_interval_phase(text: str) -> None:
    start = datetime(2025, 10, 31, 22, 13, 5)
    rule = Rule.parse(text, dtstart=start)
    expected = list(islice(rrulestr(text, dtstart=start), 30))
    assert list(islice(occurrences(rule), 30)) == expected
    assert before(rule, expected[-1] + timedelta(days=200), inclusive=True) is not None
    assert after(rule, start) == expected[0]


def test_rrule_29_hourly_set_pos_counts_every_second_of_the_period() -> None:
    rule = "FREQ=HOURLY;BYMINUTE=0;BYSECOND=0,30;BYSETPOS=2;COUNT=3"
    assert _texts(rule, start=datetime(2026, 1, 5, 9)) == [
        "01-05 09:00:30",
        "01-05 10:00:30",
        "01-05 11:00:30",
    ]


def test_a_sub_daily_period_with_more_values_than_its_bound_is_an_internal_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(subdaily, "_values_per_period", lambda freq, times: 1)
    rule = Rule.parse("FREQ=HOURLY;BYMINUTE=0,30", dtstart=datetime(2026, 1, 5, 9))
    with pytest.raises(AssertionError):
        next(occurrences(rule))


@pytest.mark.parametrize("freq", ["HOURLY", "MINUTELY", "SECONDLY", "DAILY", "YEARLY"])
def test_an_interval_longer_than_the_calendar_gives_only_dtstart(freq: str) -> None:
    rule = Rule.parse(f"FREQ={freq};INTERVAL={10**30}", dtstart=START)
    rset = RecurrenceSet(rule)
    assert list(rset) == [START]
    assert rset.before(datetime(9999, 1, 1)) == START
    assert rset.after(START) is None
    assert list(rset.between(START, datetime(9999, 1, 1))) == [START]
