import io
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from functools import partial
from pathlib import Path

import pytest

from recurkit import (
    BoundKindError,
    ICalParseError,
    QueryError,
    RecurKitError,
    RecurrenceSet,
    Rule,
    RuleSyntaxError,
    RuleValidationError,
    Series,
    SeriesError,
    TimeZoneError,
    Weekday,
    WeekdayNum,
    ZoneInfoProvider,
    parse_ics,
    parse_recurrence,
)
from recurkit import expand as ex
from recurkit.cli import main
from recurkit.ical import (
    Duration,
    Event,
    Observance,
    ObservanceKind,
    VTimezone,
    format_calendar,
    format_content_line,
    format_utc_offset,
)
from recurkit.rule import parse_rrule, validate
from recurkit.series import split
from recurkit.timezones import FakeProvider, PosixProvider, PosixZone

FAKE = FakeProvider()
DAILY = "FREQ=DAILY;COUNT=3"
START = datetime(2026, 1, 1, 9)
FLOATING = RecurrenceSet(Rule.parse(DAILY, dtstart=START))
UTC_SET = RecurrenceSet(Rule.parse(DAILY, dtstart=START.replace(tzinfo=UTC)))
ZONED = RecurrenceSet(Rule.parse(DAILY, dtstart=START, tzid="Fake/EasternEurope"), provider=FAKE)
ALL_DAY = RecurrenceSet(Rule.parse(DAILY, dtstart=START.date()))
HEAD = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:x\nBEGIN:VEVENT\nUID:a\n"
TAIL = "END:VEVENT\nEND:VCALENDAR\n"
AWARE = datetime(2026, 1, 2, tzinfo=UTC)
NAIVE = datetime(2026, 1, 2)
Query = Callable[[RecurrenceSet, datetime], object]
QUERIES: list[Query] = [
    lambda rset, moment: list(rset.between(moment, moment + timedelta(days=5))),
    lambda rset, moment: rset.after(moment),
    lambda rset, moment: rset.before(moment),
]


def _event(*lines: str) -> str:
    return HEAD + "".join(line + "\n" for line in lines) + TAIL


def _series() -> Series:
    lines = ("DTSTART:20260105T090000Z", "DURATION:PT15M", "RRULE:FREQ=DAILY;COUNT=5")
    (master,) = parse_ics(_event(*lines))
    return Series.from_event(master)


@pytest.mark.parametrize("query", QUERIES)
@pytest.mark.parametrize(("rset", "bound"), [(FLOATING, AWARE), (UTC_SET, NAIVE)])
def test_queries_reject_a_bound_of_another_kind(
    rset: RecurrenceSet, bound: datetime, query: Query
) -> None:
    with pytest.raises(BoundKindError, match="both be naive or both be aware") as caught:
        query(rset, bound)
    assert isinstance(caught.value, RecurKitError) and isinstance(caught.value, TypeError)


@pytest.mark.parametrize("query", QUERIES)
def test_queries_accept_dates_naive_times_and_other_offsets_where_they_mean_one_moment(
    query: Query,
) -> None:
    kyiv = datetime(2026, 1, 2, 9, tzinfo=timezone(timedelta(hours=2)))
    assert query(ZONED, NAIVE.replace(hour=9)) == query(ZONED, kyiv)
    assert query(ZONED, kyiv) == query(ZONED, kyiv.astimezone(timezone(timedelta(hours=-7))))
    assert list(ALL_DAY.between(datetime(2026, 1, 1, 23), date(2026, 1, 9))) == list(
        ALL_DAY.between(date(2026, 1, 1), date(2026, 1, 9))
    )
    assert query(ALL_DAY, datetime(2026, 1, 2, 12)) == query(ALL_DAY, datetime(2026, 1, 2))


@pytest.mark.parametrize(
    "call",
    [
        lambda: list(FLOATING.between(datetime(2026, 2, 1), datetime(2026, 1, 1))),
        lambda: list(ZONED.between(datetime(2026, 2, 1), datetime(2026, 1, 1))),
        lambda: list(ex.between(FLOATING.rule, datetime(2026, 2, 1), datetime(2026, 1, 1))),
        lambda: list(
            _series().between(datetime(2026, 2, 1, tzinfo=UTC), datetime(2026, 1, 1, tzinfo=UTC))
        ),
    ],
)
def test_a_reversed_window_is_a_query_error_everywhere(call: Callable[[], object]) -> None:
    with pytest.raises(QueryError, match="end of the window is before its start") as caught:
        call()
    assert isinstance(caught.value, RecurKitError) and isinstance(caught.value, ValueError)


def test_an_empty_window_is_allowed_and_inclusive_only_when_asked() -> None:
    moment = datetime(2026, 1, 2, 9)
    assert list(FLOATING.between(moment, moment)) == [moment]
    assert list(FLOATING.between(moment, moment, inclusive=False)) == []


@pytest.mark.parametrize(
    "call",
    [
        lambda: list(ex.occurrences(ZONED.rule)),
        lambda: list(ex.between(ZONED.rule, NAIVE, NAIVE + timedelta(days=3))),
        lambda: ex.after(ZONED.rule, NAIVE),
        lambda: ex.before(ZONED.rule, NAIVE),
    ],
)
def test_expand_refuses_a_zoned_rule(call: Callable[[], object]) -> None:
    with pytest.raises(TimeZoneError, match="local time only") as caught:
        call()
    assert caught.value.tzid == "Fake/EasternEurope"


@pytest.mark.parametrize(
    "call",
    [
        lambda: RecurrenceSet(
            Rule.parse(DAILY, dtstart=START, tzid="Mars/Base"), provider=FakeProvider()
        ),
        lambda: RecurrenceSet(Rule.parse(DAILY, dtstart=START, tzid="Mars/Base")),
        lambda: parse_ics(_event("DTSTART;TZID=Mars/Base:20260101T090000")),
        lambda: FAKE.utc_offset("Mars/Base", AWARE),
        lambda: FAKE.localize("Mars/Base", NAIVE),
    ],
)
def test_tz_04_unknown_tzid_is_a_time_zone_error_at_every_entry_point(
    call: Callable[[], object],
) -> None:
    with pytest.raises(TimeZoneError, match="unknown time zone") as caught:
        call()
    assert caught.value.tzid == "Mars/Base"


@pytest.mark.parametrize(
    ("rset", "value"),
    [
        (FLOATING, date(2026, 1, 5)),
        (FLOATING, datetime(2026, 1, 5, tzinfo=UTC)),
        (UTC_SET, datetime(2026, 1, 5)),
        (ALL_DAY, datetime(2026, 1, 5, 3)),
    ],
)
def test_rset_04_rdate_and_exdate_of_another_kind_are_rejected(
    rset: RecurrenceSet, value: date
) -> None:
    builds: list[Callable[[], object]] = [
        lambda: RecurrenceSet(rset.rule, rdates=[value]),
        lambda: RecurrenceSet(rset.rule, exdates=[value]),
    ]
    for build in builds:
        with pytest.raises(RuleValidationError) as caught:
            build()
        assert caught.value.requirement_id == "RSET-04"


@pytest.mark.parametrize(
    "line",
    [
        "DTSTART:20260101T090000-0800",
        "RDATE:20260105T090000-0800",
        "EXDATE:20260105T090000+0100",
        "RECURRENCE-ID:20260102T090000+0000",
    ],
)
def test_dt_03_a_utc_offset_in_a_value_is_rejected_with_the_event_line(line: str) -> None:
    lines = ["DTSTART:20260101T090000", "RRULE:FREQ=DAILY;COUNT=3", line]
    if line.startswith("DTSTART"):
        lines = [line]
    with pytest.raises(RuleValidationError) as caught:
        parse_ics(_event(*lines))
    assert caught.value.requirement_id == "DT-03"
    assert "in VEVENT on line 4" in caught.value.__notes__


@pytest.mark.parametrize(
    ("line", "requirement_id"),
    [
        ("DTSTART;TZID=Europe/Kyiv:20260101T090000Z", "DT-02"),
        ("DTSTART;VALUE=DATE;TZID=Europe/Kyiv:20260101", "DT-04"),
    ],
)
def test_dt_02_and_dt_04_tzid_with_utc_or_date_is_rejected(line: str, requirement_id: str) -> None:
    with pytest.raises(RuleValidationError) as caught:
        parse_ics(_event(line))
    assert caught.value.requirement_id == requirement_id


@pytest.mark.parametrize(
    ("text", "position"),
    [("FREQ=DAILY;BYDAY=XX", 17), ("FREQ=DAILY;;COUNT=2", 11), ("FREQ=SOMETIMES", 5)],
)
def test_syntax_errors_carry_the_position_in_the_rule_and_the_ics_line(
    text: str, position: int
) -> None:
    with pytest.raises(RuleSyntaxError) as direct:
        Rule.parse(text, dtstart=START)
    assert direct.value.position == position
    with pytest.raises(RuleSyntaxError) as in_file:
        parse_ics(_event("DTSTART:20260101T090000", f"RRULE:{text}"))
    assert in_file.value.position == position
    assert in_file.value.__notes__ == ["in RRULE on line 7", "in VEVENT on line 4"]


@pytest.mark.parametrize(
    ("text", "requirement_id"),
    [
        ("FREQ=DAILY;COUNT=2;UNTIL=20260102T000000", "RRULE-07"),
        ("FREQ=DAILY;UNTIL=20260102", "RRULE-08"),
        ("FREQ=DAILY;UNTIL=20260102T000000Z", "RRULE-09"),
        ("FREQ=DAILY;INTERVAL=0", "RRULE-05"),
        ("FREQ=DAILY;BYSETPOS=1", "RRULE-15"),
    ],
)
def test_invalid_rules_name_the_requirement_at_every_entry_point(
    text: str, requirement_id: str
) -> None:
    calls: list[Callable[[], object]] = [
        lambda: Rule.parse(text, dtstart=START),
        lambda: parse_ics(_event("DTSTART:20260101T090000", f"RRULE:{text}")),
        lambda: parse_recurrence(f"DTSTART:20260101T090000\nRRULE:{text}\n"),
    ]
    for call in calls:
        with pytest.raises(RuleValidationError) as caught:
            call()
        assert caught.value.requirement_id == requirement_id


def test_ical_errors_point_at_the_line() -> None:
    with pytest.raises(ICalParseError) as kind:
        parse_ics(_event("DTSTART:20260101T090000", "RDATE;VALUE=DATE:20260105"))
    assert kind.value.line == 7
    with pytest.raises(ICalParseError, match="RRULE is required"):
        parse_recurrence("DTSTART:20260101T090000\n")


@pytest.mark.parametrize(
    ("dtstart", "tzid"),
    [(datetime(9999, 12, 31, 23, 59), None), (datetime(9999, 12, 31, 22), "Fake/Plus0530")],
)
def test_calendar_edges_end_quietly_at_year_9999(dtstart: datetime, tzid: str | None) -> None:
    rset = RecurrenceSet(Rule.parse("FREQ=YEARLY", dtstart=dtstart, tzid=tzid), provider=FAKE)
    (only,) = list(rset)
    assert isinstance(only, datetime)
    assert only.replace(tzinfo=None) == dtstart
    assert rset.after(only) is None
    assert rset.before(only) is None
    if tzid is None:
        assert rset.after(datetime.max) is None
        assert rset.before(datetime.min) is None


def test_a_zoned_start_before_year_1_in_utc_is_a_time_zone_error() -> None:
    rule = Rule.parse("FREQ=DAILY;COUNT=2", dtstart=datetime(1, 1, 1, 0, 30), tzid="Fake/Plus0530")
    with pytest.raises(TimeZoneError, match="years 1 to 9999"):
        list(RecurrenceSet(rule, provider=FAKE))


@pytest.mark.parametrize(
    "recurrence_id",
    [
        datetime(2026, 1, 5, 10, tzinfo=UTC),
        datetime(2026, 1, 5, 9),
        date(2026, 1, 5),
        datetime(2026, 1, 20, 9, tzinfo=UTC),
    ],
)
def test_series_edits_of_a_missing_instance_are_series_errors(recurrence_id: date) -> None:
    series = _series()
    assert series.instance(recurrence_id) is None
    for edit in (series.cancel, series.restore, series.override):
        with pytest.raises(SeriesError, match="is not an instance of a") as caught:
            edit(recurrence_id)
        assert caught.value.uid == "a"


def test_cli_reports_library_errors_with_their_place_and_exit_code(tmp_path: Path) -> None:
    broken = tmp_path / "broken.ics"
    broken.write_text(_event("DTSTART:20260101T090000", "RRULE:FREQ=DAILY;BYDAY=XX"), "utf-8")
    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["expand", str(broken), "--from", "2026-01-01", "--to", "2026-01-05"], out=out, err=err
    )
    assert code == 1
    assert out.getvalue() == ""
    message = err.getvalue()
    assert "BYDAY: 'XX' is not a weekday (at position 17)" in message
    assert "in RRULE on line 7" in message
    assert str(broken) in message
    assert issubclass(RuleSyntaxError, RecurKitError)


@pytest.mark.parametrize(
    ("call", "requirement_id"),
    [
        (lambda: Duration(days=-1), "DUR-01"),
        (lambda: Duration(weeks=1, days=1), "DUR-01"),
        (lambda: Duration(seconds=60).add_to_local(date(2026, 1, 5)), "EVT-06"),
        (lambda: format_utc_offset(timedelta(hours=24)), "TZC-04"),
        (lambda: format_utc_offset(timedelta(milliseconds=1)), "TZC-04"),
        (lambda: parse_rrule(DAILY).require_dtstart(), "RULE-01"),
        (lambda: format_content_line("DTSTART", "x", {"VALUE": 'a"b'}), "ICAL-02"),
        (lambda: WeekdayNum(Weekday.MO, 0), "RRULE-06"),
        (
            lambda: Event(
                uid="a",
                start=date(2026, 1, 1),
                length=timedelta(days=1),
                tzid="Europe/Kyiv",
            ),
            "DT-04",
        ),
        (
            lambda: Observance(
                ObservanceKind.STANDARD,
                datetime(2026, 1, 1, tzinfo=UTC),
                timedelta(0),
                timedelta(0),
            ),
            "TZC-03",
        ),
        (
            lambda: VTimezone(
                " ",
                (
                    Observance(
                        ObservanceKind.STANDARD,
                        datetime(2026, 1, 1),
                        timedelta(0),
                        timedelta(0),
                    ),
                ),
            ),
            "TZC-01",
        ),
        (lambda: VTimezone("X", ()), "TZC-02"),
        (
            lambda: Observance(
                ObservanceKind.STANDARD,
                datetime(2026, 1, 1),
                timedelta(hours=24),
                timedelta(0),
            ),
            "TZC-04",
        ),
        (
            lambda: format_calendar(
                [
                    Event(
                        uid="a",
                        start=datetime(2026, 1, 1, 9, tzinfo=timezone(timedelta(hours=2))),
                        length=timedelta(hours=1),
                    )
                ]
            ),
            "DT-03",
        ),
        (
            lambda: Event(
                uid="a",
                start=START,
                length=timedelta(hours=1),
                rdates=(date(2026, 1, 2),),
            ),
            "RSET-04",
        ),
        (
            lambda: Event(
                uid="a",
                start=START.replace(microsecond=1),
                length=timedelta(hours=1),
            ),
            "DT-06",
        ),
    ],
    ids=[
        "negative-part",
        "weeks-and-days",
        "date-moved-by-seconds",
        "offset-24h",
        "offset-ms",
        "no-dtstart",
        "quote",
        "zero-byday-ordinal",
        "tzid-on-date-event",
        "aware-observance-start",
        "empty-vtimezone-tzid",
        "empty-vtimezone-observances",
        "observance-offset-24h",
        "fixed-offset-event-format",
        "mixed-event-rdates",
        "event-microseconds",
    ],
)
def test_bad_values_built_through_the_api_are_validation_errors(
    call: Callable[[], object], requirement_id: str
) -> None:
    with pytest.raises(RuleValidationError) as caught:
        call()
    assert caught.value.requirement_id == requirement_id


def test_only_a_wrong_python_type_is_a_plain_type_error() -> None:
    with pytest.raises(TypeError) as caught:
        Rule.parse(42, dtstart=START)  # type: ignore[arg-type]
    assert not isinstance(caught.value, RecurKitError)


KYIV_EVENT = ("DTSTART;TZID=Europe/Kyiv:20260105T090000", "RRULE:FREQ=DAILY;COUNT=3")


@pytest.mark.parametrize(
    ("lines", "name"),
    [
        ((*KYIV_EVENT, "RDATE;TZID=Mars/Base:20260110T090000"), "RDATE"),
        ((*KYIV_EVENT, "EXDATE;TZID=Mars/Base:20260106T090000"), "EXDATE"),
        ((KYIV_EVENT[0], "DTEND;TZID=Mars/Base:20260105T100000"), "DTEND"),
    ],
)
def test_tz_04_an_unknown_tzid_in_any_value_names_its_line(
    lines: tuple[str, ...], name: str
) -> None:
    with pytest.raises(TimeZoneError) as caught:
        parse_ics(_event(*lines))
    assert caught.value.tzid == "Mars/Base"
    assert caught.value.__notes__ == [f"in {name} on line {len(lines) + 5}", "in VEVENT on line 4"]


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        (("DTSTART:20260105T090000Z", "DTEND:2026-01-05"), "DTEND: not a DATE or DATE-TIME"),
        (("DTSTART:20260105T090000Z", "DURATION:1H"), "invalid DURATION value '1H'"),
        (("DTSTART:20260105T090000Z", "SUMMARY:a\\qb"), "invalid escape sequence"),
        (("DTSTART:20260105T090000Z", "RECURRENCE-ID:2026"), "RECURRENCE-ID: not a DATE"),
        (("DTSTART:20260105T090000Z", "DTSTART:20260106T090000Z"), "DTSTART must appear only once"),
        (("DTSTART:20260105T090000Z", "DTEND:20260105T100000Z", "DTEND:20260105T110000Z"), "DTEND"),
        (("DTSTART:20260105T090000Z", "DURATION:PT1H", "DURATION:PT2H"), "DURATION must appear"),
    ],
    ids=["dtend", "duration", "text", "recurrence-id", "two-dtstart", "two-dtend", "two-duration"],
)
def test_malformed_and_repeated_event_lines_are_ical_errors_with_their_line(
    lines: tuple[str, ...], message: str
) -> None:
    with pytest.raises(ICalParseError, match=message) as caught:
        parse_ics(_event(*lines))
    assert caught.value.line == len(lines) + 5


def _vtimezone(*lines: str) -> str:
    body = "".join(line + "\n" for line in lines)
    return (
        "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:x\nBEGIN:VTIMEZONE\nTZID:Z\nBEGIN:STANDARD\n"
        f"{body}END:STANDARD\nEND:VTIMEZONE\nEND:VCALENDAR\n"
    )


OBSERVANCE = ("TZOFFSETFROM:+0300", "TZOFFSETTO:+0200")


def test_an_invalid_rule_of_an_observance_names_the_requirement_and_its_line() -> None:
    text = _vtimezone("DTSTART:19701025T030000", *OBSERVANCE, "RRULE:FREQ=YEARLY;BYMONTH=13")
    with pytest.raises(RuleValidationError) as caught:
        parse_ics(text)
    assert caught.value.requirement_id == "RRULE-06"
    assert caught.value.__notes__ == ["in RRULE on line 10", "in VTIMEZONE Z on line 4"]


@pytest.mark.parametrize(
    ("lines", "message", "line"),
    [
        (OBSERVANCE, "STANDARD has no DTSTART", 6),
        (("DTSTART:19701025T030000", *OBSERVANCE, "RDATE:1971"), "RDATE: not a DATE", 10),
    ],
)
def test_an_observance_without_dtstart_or_with_a_bad_rdate_is_an_ical_error(
    lines: tuple[str, ...], message: str, line: int
) -> None:
    with pytest.raises(ICalParseError, match=message) as caught:
        parse_ics(_vtimezone(*lines))
    assert caught.value.line == line


@pytest.mark.parametrize(
    "call",
    [
        lambda: list(ex.between(FLOATING.rule, AWARE, AWARE + timedelta(days=3))),
        lambda: ex.after(FLOATING.rule, AWARE),
        lambda: ex.before(FLOATING.rule, AWARE),
        lambda: list(ex.between(UTC_SET.rule, NAIVE, NAIVE + timedelta(days=3))),
        lambda: ex.before(UTC_SET.rule, NAIVE),
    ],
)
def test_expand_queries_reject_a_bound_of_another_kind(call: Callable[[], object]) -> None:
    with pytest.raises(BoundKindError):
        call()


@pytest.mark.parametrize("start", [date(2026, 1, 6), datetime(2026, 1, 6, 9)])
def test_the_end_of_a_start_of_another_kind_is_a_bound_kind_error(start: date) -> None:
    master = _series().master
    with pytest.raises(BoundKindError, match="not the same kind of value as DTSTART"):
        master.end_for(start)
    (floating,) = parse_ics(_event("DTSTART:20260105T090000", "DURATION:PT15M"))
    with pytest.raises(BoundKindError):
        floating.end_for(AWARE)


def _unchanged_after(series: Series, edit: Callable[[], object]) -> None:
    before = (list(series.instances(include_cancelled=True)), series.changes())
    with pytest.raises(SeriesError):
        edit()
    assert (list(series.instances(include_cancelled=True)), series.changes()) == before


@pytest.mark.parametrize("at", [datetime(2026, 1, 7, 9), date(2026, 1, 7)])
def test_split_at_a_value_of_another_kind_is_a_series_error_and_changes_nothing(at: date) -> None:
    series = _series()
    _unchanged_after(series, lambda: split(series, at, uid="b"))


def test_split_at_another_offset_means_the_same_instant() -> None:
    at = datetime(2026, 1, 7, 11, tzinfo=timezone(timedelta(hours=2)))
    head, tail = split(_series(), at, uid="b")
    assert tail.master.start == datetime(2026, 1, 7, 9, tzinfo=UTC)
    assert [i.start for i in head.instances()][-1] == datetime(2026, 1, 6, 9, tzinfo=UTC)


def test_editing_an_instance_removed_by_exdate_is_a_series_error_and_changes_nothing() -> None:
    lines = ("DTSTART:20260105T090000Z", "DURATION:PT15M", "RRULE:FREQ=DAILY;COUNT=5")
    (master,) = parse_ics(_event(*lines, "EXDATE:20260106T090000Z"))
    series = Series.from_event(master)
    removed = datetime(2026, 1, 6, 9, tzinfo=UTC)
    for edit in (series.cancel, series.restore, series.override):
        _unchanged_after(series, partial(edit, removed))


@pytest.mark.parametrize("text", [42, b"BEGIN:VCALENDAR", None])
def test_ical_text_that_is_not_a_string_is_a_plain_type_error(text: object) -> None:
    for parse in (parse_ics, parse_recurrence):
        with pytest.raises(TypeError, match="iCalendar text must be a string") as caught:
            parse(text)  # type: ignore[arg-type]
        assert not isinstance(caught.value, RecurKitError)


def test_cli_reports_a_directory_or_a_missing_file_without_a_traceback(tmp_path: Path) -> None:
    for path in (tmp_path, tmp_path / "missing.ics"):
        out, err = io.StringIO(), io.StringIO()
        code = main(
            ["expand", str(path), "--from", "2026-01-01", "--to", "2026-01-05"], out=out, err=err
        )
        assert code == 1
        assert out.getvalue() == ""
        assert err.getvalue().startswith(f"recurkit: error: cannot read {path}: ")
        assert "Traceback" not in err.getvalue()


def test_dt_06_a_value_with_a_fraction_of_a_second_is_rejected() -> None:
    half = datetime(2026, 1, 1, 9, 0, 0, 500000)
    whole = half.replace(microsecond=0)
    calls: list[Callable[[], object]] = [
        lambda: Rule.parse(DAILY, dtstart=half),
        lambda: validate(replace(parse_rrule("FREQ=DAILY", dtstart=whole), until=half)),
        lambda: RecurrenceSet(Rule.parse(DAILY, dtstart=whole), rdates=[half]),
        lambda: RecurrenceSet(Rule.parse(DAILY, dtstart=whole), exdates=[half]),
    ]
    for call in calls:
        with pytest.raises(RuleValidationError) as caught:
            call()
        assert caught.value.requirement_id == "DT-06"


def test_event_with_tzid_and_default_provider_writes_and_reads_back() -> None:
    start = ZoneInfoProvider().localize("Europe/Kyiv", datetime(2026, 3, 10, 9))
    event = Event(uid="direct-zoned", start=start, length=timedelta(hours=1), tzid="Europe/Kyiv")
    (again,) = parse_ics(format_calendar([event]))
    assert again.start == start
    naive = Event(
        uid="naive-zoned",
        start=datetime(2026, 3, 10, 9),
        length=timedelta(hours=1),
        tzid="Europe/Kyiv",
    )
    (again_naive,) = parse_ics(format_calendar([naive]))
    assert again_naive.start == start
    with pytest.raises(TimeZoneError):
        Event(uid="bad-zone", start=start, length=timedelta(hours=1), tzid="Mars/Base")


def test_series_override_past_year_9999_is_a_dt05_validation_error() -> None:
    (master,) = parse_ics(_event("DTSTART:99991230T220000Z", "DURATION:PT1H", "RRULE:FREQ=DAILY"))
    series = Series.from_event(master)
    with pytest.raises(RuleValidationError) as caught:
        series.override(
            datetime(9999, 12, 31, 22, tzinfo=UTC),
            start=datetime(9999, 12, 31, 23, 30, tzinfo=UTC),
        )
    assert caught.value.requirement_id == "DT-05"


def test_posix_provider_handles_switches_at_both_ends_of_the_calendar() -> None:
    provider = PosixProvider({"East": "EET-2EEST,0/1,300/2", "West": "EST5EDT,M3.2.0,364/22"})
    assert provider.utc_offset("East", datetime(1, 1, 1, 0, 1, tzinfo=UTC)) == timedelta(hours=3)
    assert provider.utc_offset("East", datetime(1, 12, 1, 0, 0, tzinfo=UTC)) == timedelta(hours=2)
    assert provider.utc_offset("West", datetime(9999, 1, 15, 0, 0, tzinfo=UTC)) == timedelta(
        hours=-5
    )
    assert provider.utc_offset("West", datetime(9999, 12, 31, 23, 59, tzinfo=UTC)) == timedelta(
        hours=-4
    )
    with pytest.raises(TimeZoneError) as zone_err:
        PosixZone("Bad", timedelta(hours=25))
    assert zone_err.value.tzid == "Bad"
    with pytest.raises(TimeZoneError) as limit_err:
        PosixProvider({"Edge": "XXX24"}).localize("Edge", START)
    assert limit_err.value.tzid == "Edge"
