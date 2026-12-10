from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from recurkit import Series, SeriesError, parse_ics
from recurkit.ical import Event, EventStatus, Transparency, format_calendar
from tests.values import moment

CALENDAR = "\n".join(
    [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:x",
        "BEGIN:VEVENT",
        "UID:standup",
        "SUMMARY:Stand-up",
        "DTSTART;TZID=Europe/Kyiv:20260105T090000",
        "DURATION:PT15M",
        "RRULE:FREQ=DAILY;COUNT=5",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
)


def _series() -> Series:
    (master,) = parse_ics(CALENDAR)
    return Series.from_event(master)


def _at(day: int, hour: int = 7, minute: int = 0) -> datetime:
    return datetime(2026, 1, day, hour, minute, tzinfo=UTC)


def test_ser_04_override_changes_only_one_instance() -> None:
    series = _series()
    moved = series.override(_at(7), start=_at(7, 9), summary="Stand-up (late)")
    assert moved.overridden
    assert moved.end == _at(7, 9, 15)
    items = list(series.instances())
    assert [i.summary for i in items].count("Stand-up (late)") == 1
    assert [i.start for i in items] == [_at(5), _at(6), _at(7, 9), _at(8), _at(9)]
    assert series.overrides == [moved]


def test_ser_04_cancel_hides_the_instance_and_keeps_it_on_request() -> None:
    series = _series()
    cancelled = series.cancel(_at(6))
    assert cancelled.cancelled
    assert _at(6) not in [i.start for i in series.instances()]
    assert len(list(series.instances(include_cancelled=True))) == 5
    again = series.override(_at(6), status=EventStatus.CONFIRMED)
    assert not again.cancelled
    assert len(series.overrides) == 1


def test_restore_drops_the_override() -> None:
    series = _series()
    series.override(_at(8), end=_at(8, 8), transparency=Transparency.TRANSPARENT)
    restored = series.restore(_at(8))
    assert restored is not None
    assert not restored.overridden
    assert restored.end == _at(8, 7, 15)
    assert series.overrides == []


def test_restore_of_an_added_instance_removes_it() -> None:
    master = Event(uid="trip", start=date(2026, 5, 18), length=timedelta(days=1))
    extra = Event(
        uid="trip",
        start=date(2026, 6, 1),
        length=timedelta(days=1),
        recurrence_id=date(2026, 6, 1),
    )
    series = Series(master, [extra])
    assert len(list(series.instances())) == 2
    assert series.restore(date(2026, 6, 1)) is None
    assert [i.start for i in series.instances()] == [date(2026, 5, 18)]


def test_ser_05_only_existing_instances_can_change() -> None:
    series = _series()
    with pytest.raises(SeriesError, match="not an instance of standup") as caught:
        series.cancel(_at(10))
    assert caught.value.uid == "standup"
    with pytest.raises(SeriesError, match="not an instance"):
        series.restore(_at(6, 8))
    with pytest.raises(SeriesError, match="before start"):
        series.override(_at(7), end=_at(7, 6))
    with pytest.raises(SeriesError, match="end"):
        series.override(_at(7), end=datetime(2026, 1, 7, 8))
    with pytest.raises(SeriesError, match="start"):
        series.override(_at(7), start=date(2026, 1, 7))


def test_ser_04_all_day_override_keeps_the_length_in_days() -> None:
    master = Event(uid="duty", start=date(2026, 3, 2), length=timedelta(days=2))
    series = Series(master)
    moved = series.override(date(2026, 3, 2), start=date(2026, 3, 3))
    assert moved.end == date(2026, 3, 5)
    assert moved.moved


def test_ser_04_overrides_survive_writing_and_reading_the_calendar() -> None:
    series = _series()
    series.override(_at(7), start=_at(7, 10), summary="Stand-up; late")
    series.cancel(_at(9))
    text = format_calendar(series.events())
    assert "RECURRENCE-ID;TZID=Europe/Kyiv:20260107T090000" in text
    (master,) = parse_ics(text)
    again = Series.from_event(master)
    assert list(again.instances(include_cancelled=True)) == list(
        series.instances(include_cancelled=True)
    )


def test_ser_04_override_finds_an_instance_in_a_dst_fold_given_with_zoneinfo() -> None:
    (master,) = parse_ics(
        CALENDAR.replace(
            "TZID=Europe/Kyiv:20260105T090000", "TZID=America/New_York:20261030T013000"
        )
    )
    series = Series.from_event(master)
    rid = datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/New_York"))
    moved = series.override(rid, summary="Stand-up (fold)")
    assert moment(moved.start).astimezone(UTC) == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    assert [i.summary for i in series.instances()].count("Stand-up (fold)") == 1
    assert len(list(series.instances())) == 5


def test_ser_04_override_of_a_utc_series_in_another_offset_is_written_back() -> None:
    (master,) = parse_ics(
        CALENDAR.replace(";TZID=Europe/Kyiv:20260105T090000", ":20260105T070000Z")
    )
    series = Series.from_event(master)
    eastern = timezone(timedelta(hours=-5))
    series.override(_at(6), start=datetime(2026, 1, 6, 4, 30, tzinfo=eastern))
    (written,) = parse_ics(format_calendar(series.events()))
    again = Series.from_event(written)
    assert [i.start for i in again.instances()] == [_at(5), _at(6, 9, 30), _at(7), _at(8), _at(9)]


def test_utc_series_keeps_every_recurrence_id_and_start_in_utc() -> None:
    (master,) = parse_ics(
        CALENDAR.replace(";TZID=Europe/Kyiv:20260105T090000", ":20260105T070000Z")
    )
    series = Series.from_event(master)
    kyiv = ZoneInfo("Europe/Kyiv")
    series.override(_at(6).astimezone(kyiv), start=_at(6, 8).astimezone(kyiv))
    series.cancel(_at(7).astimezone(timezone(timedelta(hours=5))))
    assert [(moment(i.recurrence_id).tzinfo, moment(i.start).tzinfo) for i in series.overrides] == [
        (UTC, UTC),
        (UTC, UTC),
    ]


def _with_dates(*lines: str) -> Series:
    (master,) = parse_ics(CALENDAR.replace("END:VEVENT", "\n".join([*lines, "END:VEVENT"])))
    return Series.from_event(master)


def test_ser_04_an_instance_added_by_rdate_can_be_cancelled_and_moved() -> None:
    series = _with_dates("RDATE;TZID=Europe/Kyiv:20260112T090000")
    assert series.cancel(_at(12)).cancelled
    assert [item.start for item in series.instances()] == [_at(day) for day in (5, 6, 7, 8, 9)]
    series.restore(_at(12))
    moved = series.override(_at(12), start=_at(12, 10))
    assert moved.start == _at(12, 10)


def test_ser_05_a_date_removed_by_exdate_cannot_be_changed() -> None:
    series = _with_dates("EXDATE;TZID=Europe/Kyiv:20260107T090000")
    assert not series.is_instance(_at(7))
    with pytest.raises(SeriesError):
        series.cancel(_at(7))
    with pytest.raises(SeriesError):
        series.restore(_at(7))


def test_a_series_in_a_zone_of_its_file_is_written_back_with_that_zone() -> None:
    office = "\n".join(
        [
            "BEGIN:VTIMEZONE",
            "TZID:Office/Atlantis",
            "BEGIN:STANDARD",
            "DTSTART:20000101T000000",
            "TZOFFSETFROM:+0200",
            "TZOFFSETTO:+0200",
            "END:STANDARD",
            "END:VTIMEZONE",
            "BEGIN:VEVENT",
        ]
    )
    (master,) = parse_ics(
        CALENDAR.replace("Europe/Kyiv", "Office/Atlantis").replace("BEGIN:VEVENT", office)
    )
    series = Series.from_event(master)
    series.cancel(_at(7))
    series.override(_at(8), start=_at(8, 9))
    text = format_calendar(series.events())
    assert text.count("BEGIN:VTIMEZONE") == 1
    again = Series.from_event(parse_ics(text).events[0])
    assert list(again.instances(include_cancelled=True)) == list(
        series.instances(include_cancelled=True)
    )
