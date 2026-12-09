from __future__ import annotations

import heapq
from bisect import bisect_right
from collections.abc import Iterable, Iterator
from dataclasses import replace
from datetime import date, datetime, time, timedelta

from recurkit.errors import SeriesError
from recurkit.expand import Occurrence
from recurkit.ical import Event, EventStatus, Transparency
from recurkit.series.instance import Instance, same_kind, sort_key

_OFFSET_CHANGE = timedelta(days=1)


def _shifted(value: Occurrence, delta: timedelta) -> Occurrence:
    try:
        return value + delta
    except OverflowError:
        later = delta > timedelta(0)
        if isinstance(value, datetime):
            return (datetime.max if later else datetime.min).replace(tzinfo=value.tzinfo)
        return date.max if later else date.min


class Series:
    def __init__(self, master: Event, overrides: Iterable[Event] = ()):
        if master.is_override:
            raise SeriesError(f"the VEVENT on line {master.line} is an override, not a master")
        self.master = replace(master, overrides=())
        self._overrides: dict[Occurrence, Instance] = {}
        self._futures: list[Event] = []
        for override in overrides:
            if override.this_and_future:
                self._add_future(override)
            else:
                self._add(Instance.of_override(override))
        self._futures.sort(key=lambda event: sort_key(self._rid(event)))
        self._future_keys = [sort_key(self._rid(event)) for event in self._futures]
        shifts = [abs(self._shift(event)) for event in self._futures]
        self._reach = max(shifts, default=timedelta(0))

    @classmethod
    def from_event(cls, event: Event) -> Series:
        return cls(event, event.overrides)

    @property
    def uid(self) -> str:
        return self.master.uid

    @property
    def overrides(self) -> list[Instance]:
        return sorted(self._overrides.values(), key=lambda item: item.key)

    def represented(self, value: Occurrence) -> Occurrence | None:
        master = self.master
        if master.tzid is not None and isinstance(value, datetime) and value.tzinfo is None:
            return master.coerce(value)
        return master.represent(value) if same_kind(value, master.start) else None

    def canonical(self, value: Occurrence, name: str = "value") -> Occurrence:
        represented = self.represented(value)
        if represented is None:
            raise SeriesError(
                f"{name} {value!r} is not the same kind of value as DTSTART", uid=self.uid
            )
        return represented

    def _add(self, instance: Instance) -> None:
        if instance.uid != self.uid:
            raise SeriesError(f"an override of {instance.uid} cannot change {self.uid}")
        instance = replace(
            instance,
            recurrence_id=self.canonical(instance.recurrence_id, "RECURRENCE-ID"),
            start=self.canonical(instance.start, "start"),
            end=self.canonical(instance.end, "end"),
        )
        self._overrides[instance.recurrence_id] = instance

    @staticmethod
    def _rid(event: Event) -> Occurrence:
        if event.recurrence_id is None:
            raise ValueError(f"the VEVENT on line {event.line} has no RECURRENCE-ID")
        return event.recurrence_id

    def _add_future(self, event: Event) -> None:
        if event.uid != self.uid:
            raise SeriesError(f"an override of {event.uid} cannot change {self.uid}")
        if not same_kind(self._rid(event), self.master.start) or not same_kind(
            event.start, self.master.start
        ):
            raise SeriesError(
                f"the THISANDFUTURE override on line {event.line} does not fit DTSTART",
                uid=self.uid,
            )
        self._futures.append(replace(event, recurrence_id=self.canonical(self._rid(event))))

    def _wall(self, value: Occurrence) -> datetime:
        zone, provider = self.master.tzid, self.master.provider
        if isinstance(value, datetime) and value.tzinfo is not None and zone and provider:
            return provider.to_local(zone, value)
        return sort_key(value)

    def _shift(self, change: Event) -> timedelta:
        return self._wall(change.start) - self._wall(self._rid(change))

    def _moved(self, value: Occurrence, change: Event) -> Occurrence:
        shift = self._shift(change)
        if not isinstance(value, datetime):
            return value + timedelta(days=shift.days)
        zone, provider = self.master.tzid, self.master.provider
        if value.tzinfo is None or zone is None or provider is None:
            return value + shift
        return provider.localize(zone, self._wall(value) + shift)

    def _change_for(self, recurrence_id: Occurrence) -> Event | None:
        position = bisect_right(self._future_keys, sort_key(recurrence_id))
        return self._futures[position - 1] if position else None

    def _continued(self, change: Event, recurrence_id: Occurrence) -> Event:
        start = self._moved(recurrence_id, change)
        return replace(change, uid=self.uid, recurrence_id=recurrence_id, start=start, line=0)

    def range_in_force(self, recurrence_id: Occurrence) -> Event | None:
        value = self.canonical(recurrence_id, "RECURRENCE-ID")
        change = self._change_for(value)
        if change is None or self._rid(change) == value:
            return None
        return self._continued(change, value)

    def _next_start(self, value: Occurrence) -> Occurrence | None:
        if self.master.recurrence is not None:
            return self.master.recurrence.after(value)
        return next((start for start in self.master.starts() if start > value), None)

    def _written_range(self, index: int) -> Event | None:
        change = self._futures[index]
        value: Occurrence | None = self._rid(change)
        limit = self._futures[index + 1] if index + 1 < len(self._futures) else None
        while value is not None and value in self._overrides:
            value = self._next_start(value)
            if limit is not None and value is not None and value >= self._rid(limit):
                return None
        if value is None:
            return None
        return change if value == self._rid(change) else self._continued(change, value)

    def _plain(self, recurrence_id: Occurrence) -> Instance:
        base = Instance.of_master(self.master, recurrence_id)
        change = self._change_for(recurrence_id)
        if change is None:
            return base
        start = self._moved(recurrence_id, change)
        return replace(
            base,
            start=start,
            end=change.end_for(start),
            summary=change.summary,
            status=change.status,
            transparency=change.transparency,
            overridden=True,
        )

    def is_instance(self, recurrence_id: Occurrence) -> bool:
        value = self.represented(recurrence_id)
        if value is None:
            return False
        if self.master.recurrence is not None:
            return self.master.recurrence.after(value, inclusive=True) == value
        return value in set(self.master.starts())

    def instance(self, recurrence_id: Occurrence) -> Instance | None:
        value = self.represented(recurrence_id)
        if value is None:
            return None
        found = self._overrides.get(value)
        if found is not None:
            return found
        if self.is_instance(value):
            return self._plain(value)
        return None

    def _bound(self, value: Occurrence) -> Occurrence:
        start = self.master.start
        if not isinstance(start, datetime):
            return value.date() if isinstance(value, datetime) else value
        if not isinstance(value, datetime):
            zone = None if self.master.tzid is not None else start.tzinfo
            value = datetime.combine(value, time.min, tzinfo=zone)
        return self.canonical(value, "bound")

    def _in_start_order(self, items: Iterator[Instance]) -> Iterator[Instance]:
        if not self._futures:
            yield from items
            return
        reach = self._reach + (_OFFSET_CHANGE if self.master.tzid else timedelta(0))
        pending: list[tuple[tuple[datetime, datetime], Instance]] = []
        for item in items:
            limit = sort_key(item.recurrence_id) - reach
            while pending and pending[0][0][0] < limit:
                yield heapq.heappop(pending)[1]
            heapq.heappush(pending, (item.key, item))
        while pending:
            yield heapq.heappop(pending)[1]

    def _merged(self, starts: Iterable[Occurrence], extra: list[Instance]) -> Iterator[Instance]:
        plain = (self._plain(start) for start in starts if start not in self._overrides)
        ordered = sorted(extra, key=lambda item: item.key)
        return heapq.merge(self._in_start_order(plain), ordered, key=lambda item: item.key)

    def instances(self, *, include_cancelled: bool = False) -> Iterator[Instance]:
        for item in self._merged(self.master.starts(), list(self._overrides.values())):
            if include_cancelled or not item.cancelled:
                yield item

    def between(
        self, low: Occurrence, high: Occurrence, *, include_cancelled: bool = False
    ) -> Iterator[Instance]:
        low, high = self._bound(low), self._bound(high)
        window = sort_key(low), sort_key(high)
        moved = [
            item
            for item in self._overrides.values()
            if window[0] <= sort_key(item.start) < window[1]
        ]
        starts = self.master.starts_between(*self._search_window(low, high))
        for item in self._merged(starts, moved):
            inside = window[0] <= sort_key(item.start) < window[1]
            if inside and (include_cancelled or not item.cancelled):
                yield item

    def _search_window(self, low: Occurrence, high: Occurrence) -> tuple[Occurrence, Occurrence]:
        zone, provider = self.master.tzid, self.master.provider
        if not isinstance(low, datetime) or not isinstance(high, datetime) or not zone:
            return _shifted(low, -self._reach), _shifted(high, self._reach)
        assert provider is not None
        reach = self._reach + _OFFSET_CHANGE
        low_wall, high_wall = provider.to_local(zone, low), provider.to_local(zone, high)
        return _shifted(low_wall, -reach), _shifted(high_wall, reach)

    def _existing(self, recurrence_id: Occurrence) -> Instance:
        current = self.instance(recurrence_id)
        if current is None:
            raise SeriesError(f"{recurrence_id!r} is not an instance of {self.uid}", uid=self.uid)
        return current

    def override(
        self,
        recurrence_id: Occurrence,
        *,
        start: Occurrence | None = None,
        end: Occurrence | None = None,
        summary: str | None = None,
        status: EventStatus | None = None,
        transparency: Transparency | None = None,
    ) -> Instance:
        current = self._existing(recurrence_id)
        new_start = self.canonical(current.start if start is None else start, "start")
        if end is None:
            end = new_start + (sort_key(current.end) - sort_key(current.start))
        end = self.canonical(end, "end")
        if sort_key(end) < sort_key(new_start):
            raise SeriesError(f"end {end!r} is before start {new_start!r}", uid=self.uid)
        changed = replace(
            current,
            start=new_start,
            end=end,
            summary=current.summary if summary is None else summary,
            status=current.status if status is None else status,
            transparency=current.transparency if transparency is None else transparency,
            overridden=True,
        )
        self._add(changed)
        return changed

    def cancel(self, recurrence_id: Occurrence) -> Instance:
        return self.override(recurrence_id, status=EventStatus.CANCELLED)

    def restore(self, recurrence_id: Occurrence) -> Instance | None:
        current = self._existing(recurrence_id)
        self._overrides.pop(current.recurrence_id, None)
        return self.instance(current.recurrence_id)

    def _override_event(self, item: Instance) -> Event:
        return Event(
            uid=item.uid,
            start=item.start,
            length=sort_key(item.end) - sort_key(item.start),
            summary=item.summary,
            transparency=item.transparency,
            status=item.status,
            tzid=self.master.tzid,
            provider=self.master.provider,
            recurrence_id=item.recurrence_id,
        )

    def changes(self) -> list[Event]:
        return [*(self._override_event(item) for item in self.overrides), *self._futures]

    def events(self) -> list[Event]:
        singles = [self._override_event(item) for item in self.overrides]
        ranges = [self._written_range(index) for index in range(len(self._futures))]
        return [self.master, *singles, *(event for event in ranges if event is not None)]

    def __repr__(self) -> str:
        return f"Series({self.uid!r}, overrides={len(self._overrides)})"
