from datetime import UTC, datetime

from recurkit import Series, parse_ics
from recurkit.ical import EventStatus, Transparency

MASTER = [
    "BEGIN:VEVENT",
    "UID:focus",
    "SUMMARY:Focus",
    "DTSTART:20260105T090000Z",
    "DURATION:PT1H",
    "STATUS:TENTATIVE",
    "TRANSP:TRANSPARENT",
    "RRULE:FREQ=DAILY;COUNT=4",
    "END:VEVENT",
]


def _series(*blocks: list[str]) -> Series:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:x", *MASTER]
    for block in blocks:
        lines += block
    (master,) = parse_ics("\n".join([*lines, "END:VCALENDAR"]))
    return Series.from_event(master)


def _at(day: int, hour: int = 9) -> datetime:
    return datetime(2026, 1, day, hour, tzinfo=UTC)


def test_ser_01_instances_take_the_status_and_transparency_of_the_master() -> None:
    instances = list(_series().instances())
    assert {i.status for i in instances} == {EventStatus.TENTATIVE}
    assert {i.transparency for i in instances} == {Transparency.TRANSPARENT}


def test_ser_01_an_override_keeps_its_own_status_and_transparency() -> None:
    series = _series(
        [
            "BEGIN:VEVENT",
            "UID:focus",
            "RECURRENCE-ID:20260106T090000Z",
            "DTSTART:20260106T100000Z",
            "DURATION:PT1H",
            "STATUS:CONFIRMED",
            "TRANSP:OPAQUE",
            "END:VEVENT",
        ]
    )
    changed = series.instance(_at(6))
    assert changed is not None
    assert (changed.status, changed.transparency) == (EventStatus.CONFIRMED, Transparency.OPAQUE)


def test_ser_08_a_range_override_gives_its_status_and_transparency_to_later_instances() -> None:
    series = _series(
        [
            "BEGIN:VEVENT",
            "UID:focus",
            "RECURRENCE-ID;RANGE=THISANDFUTURE:20260107T090000Z",
            "DTSTART:20260107T090000Z",
            "DURATION:PT1H",
            "STATUS:CONFIRMED",
            "TRANSP:OPAQUE",
            "END:VEVENT",
        ]
    )
    fields = [(i.status, i.transparency) for i in series.instances()]
    master = (EventStatus.TENTATIVE, Transparency.TRANSPARENT)
    changed = (EventStatus.CONFIRMED, Transparency.OPAQUE)
    assert fields == [master, master, changed, changed]


def test_ser_04_moving_an_instance_keeps_its_status_and_transparency() -> None:
    series = _series()
    moved = series.override(_at(6), start=_at(6, 11))
    assert (moved.status, moved.transparency) == (EventStatus.TENTATIVE, Transparency.TRANSPARENT)
    (written,) = series.changes()
    assert (written.status, written.transparency) == (
        EventStatus.TENTATIVE,
        Transparency.TRANSPARENT,
    )


def test_ser_04_a_new_status_and_transparency_replace_the_old_ones() -> None:
    series = _series()
    changed = series.override(
        _at(6), status=EventStatus.CONFIRMED, transparency=Transparency.OPAQUE
    )
    assert (changed.status, changed.transparency) == (EventStatus.CONFIRMED, Transparency.OPAQUE)


def test_restoring_an_instance_that_was_never_changed_gives_it_back_unchanged() -> None:
    series = _series()
    restored = series.restore(_at(7))
    assert restored is not None
    assert (restored.start, restored.overridden) == (_at(7), False)
    assert series.overrides == []
