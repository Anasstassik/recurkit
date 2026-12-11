from datetime import UTC, datetime, timedelta

from recurkit import parse_ics
from recurkit.ical import format_calendar, format_event
from recurkit.timezones import PosixProvider
from tests.values import moment

HEADER = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//t//EN\n"
LAB_ZONE = (
    "BEGIN:VTIMEZONE\nTZID:Lab/East\nBEGIN:STANDARD\nDTSTART:19700101T000000\n"
    "TZOFFSETFROM:+0300\nTZOFFSETTO:+0300\nEND:STANDARD\nEND:VTIMEZONE\n"
)


def _event(uid: str, start: str) -> str:
    return f"BEGIN:VEVENT\nUID:{uid}\nDTSTART{start}\nEND:VEVENT\n"


def _calendar(*parts: str) -> str:
    return HEADER + "".join(parts) + "END:VCALENDAR\n"


def test_ical_07_a_single_calendar_has_no_parts() -> None:
    assert parse_ics(_calendar(_event("a", ":20260105T090000Z"))).parts == ()


def test_ical_07_each_part_of_a_stream_keeps_only_its_own_vtimezones() -> None:
    stream = _calendar(LAB_ZONE, _event("a", ";TZID=Lab/East:20260105T090000")) + _calendar(
        _event("b", ":20260105T090000Z")
    )
    first, second = parse_ics(stream).parts
    assert [zone.tzid for zone in first.timezones] == ["Lab/East"]
    assert second.timezones == ()


def test_parse_ics_resolves_tzids_with_the_provider_it_is_given() -> None:
    provider = PosixProvider({"Lab/West": "XXX5"})
    (event,) = parse_ics(
        _calendar(_event("a", ";TZID=Lab/West:20260105T090000")), provider=provider
    )
    start = moment(event.start)
    assert start.utcoffset() == -timedelta(hours=5)
    assert start.astimezone(UTC) == datetime(2026, 1, 5, 14, tzinfo=UTC)


def test_a_zoned_event_writes_its_rdates_and_exdates_with_its_tzid() -> None:
    (event,) = parse_ics(
        _calendar(
            "BEGIN:VEVENT\nUID:a\nDTSTART;TZID=Europe/Kyiv:20260105T090000\n"
            "RRULE:FREQ=DAILY;COUNT=3\nRDATE;TZID=Europe/Kyiv:20260110T090000\n"
            "EXDATE;TZID=Europe/Kyiv:20260106T090000\nEND:VEVENT\n"
        )
    )
    lines = format_event(event)
    assert "RDATE;TZID=Europe/Kyiv:20260110T090000" in lines
    assert "EXDATE;TZID=Europe/Kyiv:20260106T090000" in lines


def test_the_zone_of_a_file_is_written_whatever_events_come_before_it() -> None:
    calendar = parse_ics(
        _calendar(
            LAB_ZONE,
            _event("utc", ":20260105T090000Z"),
            _event("kyiv", ";TZID=Europe/Kyiv:20260105T090000"),
            _event("lab", ";TZID=Lab/East:20260105T090000"),
        )
    )
    text = format_calendar(list(calendar))
    assert text.count("BEGIN:VTIMEZONE") == 1
    assert "TZID:Lab/East" in text
