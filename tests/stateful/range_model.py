from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

Row = tuple[datetime, datetime, str, str, bool]


@dataclass(frozen=True)
class Clock:
    kind: str

    def wall(self, value: datetime) -> datetime:
        if self.kind == "floating":
            return value
        if self.kind == "utc":
            return value.astimezone(UTC).replace(tzinfo=None)
        return value.astimezone(ZoneInfo(self.kind)).replace(tzinfo=None)

    def instant(self, wall: datetime) -> datetime:
        if self.kind == "floating":
            return wall
        if self.kind == "utc":
            return wall.replace(tzinfo=UTC)
        return wall.replace(tzinfo=ZoneInfo(self.kind)).astimezone(UTC)

    def text(self, value: datetime) -> str:
        return f"{self.wall(value):%Y%m%dT%H%M%S}"


@dataclass(frozen=True)
class Change:
    start: datetime
    summary: str
    cancelled: bool


@dataclass(frozen=True)
class Range:
    recurrence_id: datetime
    shift: timedelta
    summary: str
    cancelled: bool


class RangeModel:
    def __init__(self, clock: Clock, uid: str, starts: list[datetime], ranges: list[Range]):
        self.clock = clock
        self.owner = dict.fromkeys(starts, uid)
        self.ranges = sorted(ranges, key=lambda item: item.recurrence_id)
        self.singles: dict[datetime, Change] = {}

    def plain(self, recurrence_id: datetime) -> Change:
        applying = [item for item in self.ranges if item.recurrence_id <= recurrence_id]
        if not applying:
            return Change(recurrence_id, "Sync", False)
        latest = applying[-1]
        start = self.clock.instant(self.clock.wall(recurrence_id) + latest.shift)
        return Change(start, latest.summary, latest.cancelled)

    def current(self, recurrence_id: datetime) -> Change:
        return self.singles.get(recurrence_id) or self.plain(recurrence_id)

    def ids(self) -> list[datetime]:
        return sorted(self.owner)

    def split(self, at: datetime, uid: str) -> None:
        old = self.owner[at]
        for recurrence_id, owner in self.owner.items():
            if owner == old and recurrence_id >= at:
                self.owner[recurrence_id] = uid

    def rows(self, uid: str) -> list[Row]:
        rows = [
            (change.start, recurrence_id, uid, change.summary, change.cancelled)
            for recurrence_id, owner in self.owner.items()
            if owner == uid
            for change in [self.current(recurrence_id)]
        ]
        return sorted(rows, key=lambda row: row[:2])
