from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from recurkit import Series, parse_ics
from recurkit.ical import Event
from tests.values import moments


def _event(*lines: str) -> Event:
    text = "\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:x",
            "BEGIN:VEVENT",
            "UID:e",
            *lines,
            "END:VEVENT",
            "END:VCALENDAR",
        ]
    )
    (event,) = parse_ics(text)
    return event


def test_a_single_all_day_event_is_found_with_datetime_bounds_by_their_day() -> None:
    event = _event("DTSTART;VALUE=DATE:20260106")
    assert list(event.starts_between(datetime(2026, 1, 6, 12), datetime(2026, 1, 7, 12))) == [
        date(2026, 1, 6)
    ]
    assert list(event.starts_between(datetime(2026, 1, 5, 12), datetime(2026, 1, 6, 12))) == []


def test_a_single_utc_event_takes_date_bounds_as_utc_midnight() -> None:
    event = _event("DTSTART:20260106T003000Z")
    assert list(event.starts_between(date(2026, 1, 6), date(2026, 1, 7))) == [
        datetime(2026, 1, 6, 0, 30, tzinfo=UTC)
    ]
    assert list(event.starts_between(date(2026, 1, 5), date(2026, 1, 6))) == []


def test_a_single_floating_event_takes_date_bounds_as_local_midnight() -> None:
    event = _event("DTSTART:20260106T003000")
    assert list(event.starts_between(date(2026, 1, 6), date(2026, 1, 7))) == [
        datetime(2026, 1, 6, 0, 30)
    ]


def test_a_single_zoned_event_takes_naive_and_date_bounds_in_its_zone() -> None:
    event = _event("DTSTART;TZID=Europe/Kyiv:20260106T013000")
    start = datetime(2026, 1, 5, 23, 30, tzinfo=UTC)
    by_day = moments(event.starts_between(date(2026, 1, 6), date(2026, 1, 7)))
    assert [v.astimezone(UTC) for v in by_day] == [start]
    naive = event.starts_between(datetime(2026, 1, 6, 1), datetime(2026, 1, 6, 2))
    assert [v.astimezone(UTC) for v in moments(naive)] == [start]
    assert list(event.starts_between(date(2026, 1, 5), date(2026, 1, 6))) == []


def test_a_single_zoned_event_takes_aware_bounds_as_instants() -> None:
    event = _event("DTSTART;TZID=Europe/Kyiv:20260106T013000")
    kyiv = ZoneInfo("Europe/Kyiv")
    low = datetime(2026, 1, 6, 1, 30, tzinfo=kyiv)
    found = list(event.starts_between(low, low + timedelta(minutes=1)))
    assert [v.astimezone(UTC) for v in moments(found)] == [datetime(2026, 1, 5, 23, 30, tzinfo=UTC)]


def _series(dtstart: str) -> Series:
    (master,) = parse_ics(
        "\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "PRODID:x",
                "BEGIN:VEVENT",
                "UID:s",
                dtstart,
                "RRULE:FREQ=DAILY;COUNT=4",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
    )
    return Series.from_event(master)


def test_an_all_day_series_is_found_with_datetime_bounds_by_their_day() -> None:
    series = _series("DTSTART;VALUE=DATE:20260105")
    window = series.between(datetime(2026, 1, 6, 12), datetime(2026, 1, 8, 12))
    assert [i.start for i in window] == [date(2026, 1, 6), date(2026, 1, 7)]


def test_a_utc_series_takes_date_bounds_as_utc_midnight() -> None:
    series = _series("DTSTART:20260105T003000Z")
    window = series.between(date(2026, 1, 6), date(2026, 1, 8))
    assert [i.start for i in window] == [
        datetime(2026, 1, 6, 0, 30, tzinfo=UTC),
        datetime(2026, 1, 7, 0, 30, tzinfo=UTC),
    ]


def test_a_floating_series_takes_date_bounds_as_local_midnight() -> None:
    series = _series("DTSTART:20260105T003000")
    window = series.between(date(2026, 1, 6), date(2026, 1, 7))
    assert [i.start for i in window] == [datetime(2026, 1, 6, 0, 30)]


def test_a_zoned_series_takes_aware_bounds_as_instants() -> None:
    series = _series("DTSTART;TZID=Europe/Kyiv:20260105T013000")
    kyiv = ZoneInfo("Europe/Kyiv")
    low = datetime(2026, 1, 6, 1, 30, tzinfo=kyiv)
    window = series.between(low, low + timedelta(minutes=1))
    assert [i.start for i in window] == [datetime(2026, 1, 5, 23, 30, tzinfo=UTC)]
