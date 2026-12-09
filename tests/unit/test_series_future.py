from datetime import UTC, date, datetime, timedelta

from recurkit import Series, parse_ics
from recurkit.ical import EventStatus, format_calendar
from recurkit.series import load_series, split
from tests.values import moment

KYIV = "Europe/Kyiv"


def _ics(*blocks: list[str]) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:x"]
    for block in blocks:
        lines += ["BEGIN:VEVENT", "UID:sync", *block, "END:VEVENT"]
    return "\n".join([*lines, "END:VCALENDAR"])


MASTER = [
    "SUMMARY:Sync",
    f"DTSTART;TZID={KYIV}:20260319T100000",
    "DURATION:PT1H",
    "RRULE:FREQ=WEEKLY;COUNT=5",
]


def _future(rid: str, start: str, *extra: str) -> list[str]:
    return [
        f"RECURRENCE-ID;RANGE=THISANDFUTURE;TZID={KYIV}:{rid}",
        f"DTSTART;TZID={KYIV}:{start}",
        *extra,
    ]


def _series(*overrides: list[str]) -> Series:
    return _series_of(MASTER, *overrides)


def _series_of(master: list[str], *overrides: list[str]) -> Series:
    return load_series(parse_ics(_ics(master, *overrides)))["sync"]


def _walls(series: Series, **kwargs: bool) -> list[tuple[str, str]]:
    return [(f"{item.start:%m-%d %H:%M}", item.summary) for item in series.instances(**kwargs)]


def test_ser_08_thisandfuture_moves_every_later_instance_by_the_same_wall_time() -> None:
    series = _series(
        _future("20260326T100000", "20260326T113000", "SUMMARY:Sync v2", "DURATION:PT30M")
    )
    assert _walls(series) == [
        ("03-19 10:00", "Sync"),
        ("03-26 11:30", "Sync v2"),
        ("04-02 11:30", "Sync v2"),
        ("04-09 11:30", "Sync v2"),
        ("04-16 11:30", "Sync v2"),
    ]
    first, second = list(series.instances())[1:3]
    assert moment(first.start).utcoffset() == timedelta(hours=2)
    assert moment(second.start).utcoffset() == timedelta(hours=3)
    assert moment(second.end) - moment(second.start) == timedelta(minutes=30)
    assert second.recurrence_id == datetime(2026, 4, 2, 7, tzinfo=UTC)
    assert second.overridden and second.moved


def test_ser_08_single_override_and_a_later_range_both_apply() -> None:
    series = _series(
        _future("20260402T100000", "20260402T090000", "SUMMARY:Early"),
        [f"RECURRENCE-ID;TZID={KYIV}:20260409T100000", f"DTSTART;TZID={KYIV}:20260410T100000"],
        _future("20260416T100000", "20260416T100000", "SUMMARY:Back"),
    )
    assert _walls(series) == [
        ("03-19 10:00", "Sync"),
        ("03-26 10:00", "Sync"),
        ("04-02 09:00", "Early"),
        ("04-10 10:00", ""),
        ("04-16 10:00", "Back"),
    ]
    found = series.instance(datetime(2026, 4, 2, 7, tzinfo=UTC))
    assert found is not None and found.summary == "Early"


def test_thisandfuture_cancel_ends_the_series_but_keeps_the_instances_on_request() -> None:
    series = _series(_future("20260402T100000", "20260402T100000", "STATUS:CANCELLED"))
    assert len(list(series.instances())) == 2
    cancelled = list(series.instances(include_cancelled=True))[2:]
    assert [item.status for item in cancelled] == [EventStatus.CANCELLED] * 3


def test_window_finds_an_instance_moved_into_it_from_outside() -> None:
    series = _series(_future("20260326T100000", "20260327T100000"))
    low = datetime(2026, 4, 3, tzinfo=UTC)
    window = list(series.between(low, low + timedelta(days=1)))
    assert [item.recurrence_id for item in window] == [datetime(2026, 4, 2, 7, tzinfo=UTC)]
    before = list(series.between(low - timedelta(days=1), low))
    assert before == []


def test_all_day_range_moves_by_days_and_is_written_back() -> None:
    text = _ics(
        ["DTSTART;VALUE=DATE:20260105", "RRULE:FREQ=WEEKLY;COUNT=3"],
        ["RECURRENCE-ID;RANGE=THISANDFUTURE;VALUE=DATE:20260112", "DTSTART;VALUE=DATE:20260114"],
    )
    series = load_series(parse_ics(text))["sync"]
    starts = [item.start for item in series.instances()]
    assert starts == [date(2026, 1, 5), date(2026, 1, 14), date(2026, 1, 21)]
    again = load_series(parse_ics(format_calendar(series.events())))["sync"]
    assert [item.start for item in again.instances()] == starts


def test_load_series_keys_masters_by_uid_and_skips_lonely_overrides() -> None:
    lonely = (
        "BEGIN:VEVENT\nUID:other\nRECURRENCE-ID:20260107T070000Z\n"
        "DTSTART:20260107T080000Z\nEND:VEVENT\n"
    )
    text = _ics(MASTER).replace("END:VCALENDAR", lonely + "END:VCALENDAR")
    loaded = load_series(parse_ics(text))
    assert list(loaded) == ["sync"]
    assert loaded["sync"].uid == "sync"


def test_ser_08_thisandfuture_override_is_written_back_with_its_range() -> None:
    series = _series(_future("20260326T100000", "20260326T113000", "SUMMARY:Sync v2"))
    again = load_series(parse_ics(format_calendar(series.events())))["sync"]
    assert _walls(again) == _walls(series)


def test_thisandfuture_override_is_written_with_the_range_parameter() -> None:
    series = _series(_future("20260326T100000", "20260326T113000"))
    text = format_calendar(series.events())
    assert "RECURRENCE-ID;TZID=Europe/Kyiv;RANGE=THISANDFUTURE:20260326T100000\r\n" in text


def _written_back(series: Series) -> Series:
    return load_series(parse_ics(format_calendar(series.events())))[series.uid]


def test_ser_06_split_after_a_thisandfuture_override_keeps_the_moved_instances() -> None:
    series = _series(_future("20260326T100000", "20260326T113000", "SUMMARY:Sync v2"))
    head, tail = split(series, datetime(2026, 4, 9, 7, tzinfo=UTC), uid="sync-2")
    assert _walls(head) == [
        ("03-19 10:00", "Sync"),
        ("03-26 11:30", "Sync v2"),
        ("04-02 11:30", "Sync v2"),
    ]
    assert _walls(tail) == [("04-09 11:30", "Sync v2"), ("04-16 11:30", "Sync v2")]
    assert _walls(_written_back(tail)) == _walls(tail)


def test_ser_06_split_on_an_overridden_instance_keeps_the_range_for_later_ones() -> None:
    series = _series(_future("20260326T100000", "20260326T113000", "SUMMARY:Sync v2"))
    series.override(datetime(2026, 4, 9, 7, tzinfo=UTC), summary="Sync (demo)")
    _, tail = split(series, datetime(2026, 4, 9, 7, tzinfo=UTC), uid="sync-2")
    expected = [("04-09 11:30", "Sync (demo)"), ("04-16 11:30", "Sync v2")]
    assert _walls(tail) == expected
    assert _walls(_written_back(tail)) == expected


def test_ser_06_split_after_a_cancelling_range_keeps_the_tail_cancelled() -> None:
    series = _series(_future("20260326T100000", "20260326T100000", "STATUS:CANCELLED"))
    _, tail = split(series, datetime(2026, 4, 9, 7, tzinfo=UTC), uid="sync-2")
    assert _walls(tail) == []
    assert len(list(tail.instances(include_cancelled=True))) == 2


def test_ser_08_cancelling_the_first_moved_instance_can_be_written_back() -> None:
    series = _series(_future("20260326T100000", "20260326T113000", "SUMMARY:Sync v2"))
    series.cancel(datetime(2026, 3, 26, 8, tzinfo=UTC))
    assert _walls(_written_back(series)) == [
        ("03-19 10:00", "Sync"),
        ("04-02 11:30", "Sync v2"),
        ("04-09 11:30", "Sync v2"),
        ("04-16 11:30", "Sync v2"),
    ]


def test_range_under_overridden_instances_is_written_from_the_first_free_one() -> None:
    series = _series(
        _future("20260326T100000", "20260326T113000", "SUMMARY:Sync v2"),
        _future("20260416T100000", "20260416T090000", "SUMMARY:Sync v3"),
    )
    series.cancel(datetime(2026, 3, 26, 8, tzinfo=UTC))
    series.override(datetime(2026, 4, 2, 7, tzinfo=UTC), summary="Moved")
    ranges = [event.recurrence_id for event in series.events() if event.this_and_future]
    assert ranges == [datetime(2026, 4, 9, 7, tzinfo=UTC), datetime(2026, 4, 16, 7, tzinfo=UTC)]
    assert _walls(_written_back(series), include_cancelled=True) == _walls(
        series, include_cancelled=True
    )


def test_range_whose_instances_are_all_overridden_is_not_written() -> None:
    series = _series(
        _future("20260409T100000", "20260409T113000", "SUMMARY:Sync v2"),
        _future("20260416T100000", "20260416T090000", "SUMMARY:Sync v3"),
    )
    series.cancel(datetime(2026, 4, 9, 7, tzinfo=UTC))
    assert [event.summary for event in series.events() if event.this_and_future] == ["Sync v3"]
    assert _walls(_written_back(series), include_cancelled=True) == _walls(
        series, include_cancelled=True
    )


def _night(zone: str, start: str) -> list[str]:
    return [
        "SUMMARY:Night",
        f"DTSTART;TZID={zone}:{start}",
        "DURATION:PT30M",
        "RRULE:FREQ=DAILY;COUNT=3",
    ]


def test_window_finds_an_instance_moved_into_it_across_the_end_of_summer_time() -> None:
    series = _series_of(
        _night(KYIV, "20261024T023000"), _future("20261024T023000", "20261024T043000")
    )
    low = datetime(2026, 10, 25, 2, tzinfo=UTC)
    window = list(series.between(low, low + timedelta(hours=1)))
    assert [moment(item.start) for item in window] == [datetime(2026, 10, 25, 2, 30, tzinfo=UTC)]


def test_window_near_the_last_day_of_the_calendar_keeps_the_range_override() -> None:
    last_days = ["SUMMARY:Last", "DTSTART:99991229T090000Z", "RRULE:FREQ=DAILY"]
    series = _series_of(
        last_days,
        ["RECURRENCE-ID;RANGE=THISANDFUTURE:99991230T090000Z", "DTSTART:99991230T100000Z"],
    )
    low = datetime(9999, 12, 31, tzinfo=UTC)
    window = list(series.between(low, low + timedelta(hours=23)))
    assert [moment(item.start) for item in window] == [datetime(9999, 12, 31, 10, tzinfo=UTC)]


def test_window_near_the_first_day_of_the_calendar_keeps_the_range_override() -> None:
    first_days = ["SUMMARY:First", "DTSTART:00010101T090000Z", "RRULE:FREQ=DAILY;COUNT=3"]
    series = _series_of(
        first_days,
        ["RECURRENCE-ID;RANGE=THISANDFUTURE:00010102T090000Z", "DTSTART:00010102T080000Z"],
    )
    low = datetime(1, 1, 1, tzinfo=UTC)
    window = list(series.between(low, low + timedelta(days=2)))
    assert [moment(item.start) for item in window] == [
        datetime(1, 1, 1, 9, tzinfo=UTC),
        datetime(1, 1, 2, 8, tzinfo=UTC),
    ]


def test_hourly_windows_around_the_end_of_summer_time_agree_with_the_full_listing() -> None:
    cases = [
        (
            KYIV,
            "20261023T013000",
            "20261024T013000",
            "20261024T043000",
            datetime(2026, 10, 24, 18, tzinfo=UTC),
        ),
        (
            KYIV,
            "20261023T043000",
            "20261024T043000",
            "20261024T013000",
            datetime(2026, 10, 24, 18, tzinfo=UTC),
        ),
        (
            "America/New_York",
            "20261030T003000",
            "20261031T003000",
            "20261031T033000",
            datetime(2026, 11, 1, tzinfo=UTC),
        ),
    ]
    for zone, start, rid, moved, first in cases:
        override = [
            f"RECURRENCE-ID;RANGE=THISANDFUTURE;TZID={zone}:{rid}",
            f"DTSTART;TZID={zone}:{moved}",
        ]
        series = _series_of(_night(zone, start), override)
        every = [moment(item.start) for item in series.instances()]
        for hour in range(24):
            low = first + timedelta(hours=hour)
            high = low + timedelta(hours=1)
            window = [moment(item.start) for item in series.between(low, high)]
            assert window == [value for value in every if low <= value < high]


def test_ser_08_ranges_listed_in_reverse_apply_in_order_of_their_recurrence_id() -> None:
    series = _series(
        _future("20260402T100000", "20260402T120000", "SUMMARY:Late"),
        _future("20260326T100000", "20260326T110000", "SUMMARY:Early"),
    )
    assert _walls(series) == [
        ("03-19 10:00", "Sync"),
        ("03-26 11:00", "Early"),
        ("04-02 12:00", "Late"),
        ("04-09 12:00", "Late"),
        ("04-16 12:00", "Late"),
    ]


def test_instances_come_in_start_order_when_a_range_moves_one_past_another() -> None:
    series = _series(
        _future("20260326T100000", "20260403T090000", "SUMMARY:Next week"),
        _future("20260402T100000", "20260402T100000", "SUMMARY:Back"),
    )
    assert _walls(series) == [
        ("03-19 10:00", "Sync"),
        ("04-02 10:00", "Back"),
        ("04-03 09:00", "Next week"),
        ("04-09 10:00", "Back"),
        ("04-16 10:00", "Back"),
    ]
    low = datetime(2026, 3, 31, tzinfo=UTC)
    window = [f"{item.start:%m-%d}" for item in series.between(low, low + timedelta(days=4))]
    assert window == ["04-02", "04-03"]


def test_ser_06_split_keeps_a_range_hidden_under_a_single_change() -> None:
    series = _series(_future("20260326T100000", "20260326T113000", "SUMMARY:Sync v2"))
    rid = datetime(2026, 3, 26, 8, tzinfo=UTC)
    series.cancel(rid)
    head, tail = split(series, datetime(2026, 4, 2, 7, tzinfo=UTC), uid="sync-2")
    restored = head.restore(rid)
    assert restored is not None and (f"{restored.start:%H:%M}", restored.summary) == (
        "11:30",
        "Sync v2",
    )
    again = _written_back(tail)
    assert (
        _walls(again)
        == _walls(tail)
        == [
            ("04-02 11:30", "Sync v2"),
            ("04-09 11:30", "Sync v2"),
            ("04-16 11:30", "Sync v2"),
        ]
    )
