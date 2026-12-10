from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta

from recurkit.errors import TimeZoneError
from recurkit.expand import before, occurrences
from recurkit.ical.vtimezone import Observance, VTimezone
from recurkit.timezones import TimeZoneProvider, Transition

_OFFSET_ROOM = timedelta(days=2)
_EARLIEST_UTC = datetime.min + _OFFSET_ROOM
_LATEST_UTC = datetime.max - _OFFSET_ROOM


def onsets(observance: Observance, until: datetime) -> Iterator[datetime]:
    yield observance.start
    if observance.rule is not None:
        for value in occurrences(observance.rule, until=until):
            if isinstance(value, datetime) and value != observance.start:
                yield value
    yield from (value for value in observance.rdates if value <= until)


def last_onset(observance: Observance, local: datetime) -> datetime | None:
    if local < observance.start:
        return None
    found = observance.start
    if observance.rule is not None:
        value = before(observance.rule, local, inclusive=True)
        if isinstance(value, datetime) and value > found:
            found = value
    index = bisect_right(observance.rdates, local)
    if index and observance.rdates[index - 1] > found:
        found = observance.rdates[index - 1]
    return found


def _local(instant: datetime, offset: timedelta) -> datetime:
    utc = instant.astimezone(UTC).replace(tzinfo=None)
    return min(max(utc, _EARLIEST_UTC), _LATEST_UTC) + offset


class ZoneTransitions:
    def __init__(self, zone: VTimezone):
        self.zone = zone
        self.initial = min(zone.observances, key=lambda o: o.start).offset_from

    def offset_at(self, instant: datetime) -> timedelta:
        latest: tuple[datetime, timedelta] | None = None
        for observance in self.zone.observances:
            onset = last_onset(observance, _local(instant, observance.offset_from))
            if onset is None:
                continue
            change = (onset - observance.offset_from, observance.offset_to)
            latest = change if latest is None else max(latest, change)
        return self.initial if latest is None else latest[1]

    def transitions(self, until: datetime) -> list[Transition]:
        changes = sorted(
            Transition((local - o.offset_from).replace(tzinfo=UTC), o.offset_to)
            for o in self.zone.observances
            for local in onsets(o, _local(until, o.offset_from))
        )
        return [change for change in changes if change.at <= until]


class VTimezoneProvider(TimeZoneProvider):
    def __init__(self, zones: Iterable[VTimezone], fallback: TimeZoneProvider | None = None):
        self._zones = {zone.tzid: ZoneTransitions(zone) for zone in zones}
        self.fallback = fallback

    def timezone(self, tzid: str) -> VTimezone | None:
        zone = self._zones.get(tzid)
        return None if zone is None else zone.zone

    def has_zone(self, tzid: str) -> bool:
        if tzid in self._zones:
            return True
        return self.fallback is not None and self.fallback.has_zone(tzid)

    def _offset(self, tzid: str, instant: datetime) -> timedelta:
        zone = self._zones.get(tzid)
        if zone is not None:
            return zone.offset_at(instant)
        if self.fallback is None:
            raise TimeZoneError("unknown time zone", tzid=tzid)
        return self.fallback.utc_offset(tzid, instant)

    def transitions(self, tzid: str, until: datetime) -> list[Transition]:
        zone = self._zones.get(tzid)
        if zone is None:
            raise TimeZoneError("the zone has no VTIMEZONE in this calendar", tzid=tzid)
        return zone.transitions(until)
