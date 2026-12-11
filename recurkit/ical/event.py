from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta, timezone
from enum import Enum

from recurkit.calendar_math import ascii_upper, shifted
from recurkit.errors import BoundKindError, ICalParseError, QueryError, RuleValidationError
from recurkit.expand import Occurrence
from recurkit.ical.components import Component
from recurkit.ical.contentline import ContentLine
from recurkit.ical.recurrence import DateCollector, DateValue, build_recurrence, parse_date_value
from recurkit.ical.values import Duration, parse_duration
from recurkit.recurrence_set import RecurrenceSet, ValueKind, merge_unique, unique_sorted
from recurkit.timezones import TimeZoneProvider, ZoneInfoProvider

_ONE_DAY = Duration(days=1)
_NO_TIME = Duration()


class Transparency(Enum):
    OPAQUE = "OPAQUE"
    TRANSPARENT = "TRANSPARENT"


class EventStatus(Enum):
    TENTATIVE = "TENTATIVE"
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class Event:
    uid: str
    start: Occurrence
    length: timedelta | Duration
    summary: str = ""
    transparency: Transparency = Transparency.OPAQUE
    status: EventStatus | None = None
    recurrence: RecurrenceSet | None = field(default=None, compare=False)
    rdates: tuple[Occurrence, ...] = ()
    exdates: frozenset[Occurrence] = frozenset()
    tzid: str | None = None
    provider: TimeZoneProvider | None = field(default=None, compare=False, repr=False)
    line: int = 0
    recurrence_id: Occurrence | None = None
    this_and_future: bool = False
    overrides: tuple[Event, ...] = field(default=(), compare=False)

    def __post_init__(self) -> None:
        if self.this_and_future and self.recurrence_id is None:
            raise RuleValidationError("RID-02", "RANGE=THISANDFUTURE needs a RECURRENCE-ID")
        if self.tzid is not None and not isinstance(self.start, datetime):
            raise RuleValidationError("DT-04", "TZID must not be applied to a DATE value")
        provider = self.provider
        if self.tzid is not None:
            if provider is None:
                provider = (
                    self.recurrence.provider
                    if self.recurrence is not None and self.recurrence.provider is not None
                    else ZoneInfoProvider()
                )
                object.__setattr__(self, "provider", provider)
            provider.check_zone(self.tzid)
        kind = ValueKind.of(self.start, self.tzid)
        for value in (*self.rdates, *self.exdates):
            if not kind.accepts(value):
                raise RuleValidationError(
                    "RSET-04", f"{value!r} is not the same kind of value as DTSTART"
                )
        for value in (self.start, *self.rdates, *self.exdates, self.recurrence_id):
            if isinstance(value, datetime) and value.microsecond:
                raise RuleValidationError("DT-06", f"{value!r} has a fraction of a second")
        if self.tzid is not None and provider is not None:
            object.__setattr__(self, "start", _localized(self.start, self.tzid, provider))
            if self.recurrence_id is not None:
                object.__setattr__(
                    self, "recurrence_id", _localized(self.recurrence_id, self.tzid, provider)
                )
            rdates = (_localized(value, self.tzid, provider) for value in self.rdates)
            exdates = (_localized(value, self.tzid, provider) for value in self.exdates)
            object.__setattr__(self, "rdates", tuple(unique_sorted(rdates)))
            object.__setattr__(self, "exdates", frozenset(exdates))
        else:
            object.__setattr__(self, "rdates", tuple(unique_sorted(self.rdates)))

    @property
    def all_day(self) -> bool:
        return not isinstance(self.start, datetime)

    @property
    def end(self) -> Occurrence:
        return self.end_for(self.start)

    @property
    def is_override(self) -> bool:
        return self.recurrence_id is not None

    def override_for(self, recurrence_id: Occurrence) -> Event | None:
        return next((o for o in self.overrides if o.recurrence_id == recurrence_id), None)

    @property
    def cancelled(self) -> bool:
        return self.status is EventStatus.CANCELLED

    def represent(self, value: Occurrence) -> Occurrence:
        aware = isinstance(self.start, datetime) and self.start.tzinfo is not None
        if not aware or not isinstance(value, datetime) or value.tzinfo is None:
            return value
        return self._zone(value) if self.tzid is not None else value.astimezone(UTC)

    def coerce(self, bound: Occurrence) -> Occurrence:
        if self.recurrence is not None:
            return self.recurrence.coerce(bound)
        if not isinstance(self.start, datetime):
            return bound.date() if isinstance(bound, datetime) else bound
        if not isinstance(bound, datetime):
            zone = None if self.tzid is not None else self.start.tzinfo
            bound = datetime.combine(bound, time.min, tzinfo=zone)
        if bound.tzinfo is None and self.tzid is not None and self.provider is not None:
            return self.provider.localize(self.tzid, bound)
        if bound.tzinfo is not None and self.tzid is not None:
            return bound.astimezone(UTC)
        return self.represent(bound)

    def _zone(self, instant: datetime) -> datetime:
        if self.tzid is None or self.provider is None:
            return instant
        utc = instant.astimezone(UTC)
        zone = timezone(self.provider.utc_offset(self.tzid, utc), self.tzid)
        try:
            return utc.astimezone(zone)
        except OverflowError:
            raise RuleValidationError(
                "DT-05", f"{utc.isoformat()} has no local time in years 1 to 9999 in {self.tzid}"
            ) from None

    def end_for(self, start: Occurrence) -> Occurrence:
        if not ValueKind.of(self.start, self.tzid).accepts(start):
            raise BoundKindError(f"start {start!r} is not the same kind of value as DTSTART")
        if not isinstance(start, datetime):
            if isinstance(self.length, Duration):
                return self.length.add_to_local(start)
            return shifted(start, timedelta(days=self.length.days))
        if isinstance(self.length, timedelta):
            exact = self.length
        else:
            exact = self.length.exact
            if self.length.nominal_days:
                start = self._shift_days(start, self.length.nominal_days)
        if start.tzinfo is None:
            return shifted(start, exact)
        return self._zone(shifted(start.astimezone(UTC), exact))

    def _shift_days(self, start: datetime, days: int) -> datetime:
        if start.tzinfo is None or self.tzid is None or self.provider is None:
            return shifted(start, timedelta(days=days))
        local = shifted(self.provider.to_local(self.tzid, start), timedelta(days=days))
        return self.provider.localize(self.tzid, local)

    def starts_between(self, low: Occurrence, high: Occurrence) -> Iterator[Occurrence]:
        low, high = self.coerce(low), self.coerce(high)
        if high < low:
            raise QueryError("the end of the window is before its start")
        values = self.recurrence.between(low, high) if self.recurrence else self.starts()
        for value in values:
            if value >= high:
                return
            if value >= low:
                yield value

    def starts(self) -> Iterator[Occurrence]:
        if self.recurrence is not None:
            yield from self.recurrence.occurrences()
            return
        for value in merge_unique([self.start], self.rdates):
            if value not in self.exdates:
                yield value


def _localized(value: Occurrence, tzid: str, provider: TimeZoneProvider) -> Occurrence:
    if not isinstance(value, datetime) or value.tzinfo is not None:
        return value
    return provider.localize(tzid, value)


def _place(value: Occurrence, dtstart: DateValue, provider: TimeZoneProvider) -> Occurrence:
    return value if dtstart.tzid is None else _localized(value, dtstart.tzid, provider)


def _floating(item: DateValue) -> bool:
    return isinstance(item.value, datetime) and item.value.tzinfo is None and item.tzid is None


def _check_end(end: DateValue, dtstart: DateValue, line: ContentLine) -> None:
    if end.is_date != dtstart.is_date:
        raise RuleValidationError("EVT-04", "DTEND must have the same value type as DTSTART")
    if _floating(end) != _floating(dtstart):
        raise RuleValidationError(
            "EVT-04", f"DTEND on line {line.line} must be floating exactly when DTSTART is"
        )


def _length(
    component: Component, dtstart: DateValue, start: Occurrence, provider: TimeZoneProvider
) -> timedelta | Duration:
    end_line, duration_line = component.first("DTEND"), component.first("DURATION")
    if end_line is not None and duration_line is not None:
        raise RuleValidationError("EVT-02", "DTEND and DURATION must not both be present")
    if end_line is not None:
        with end_line.located():
            end_value = parse_date_value(end_line.value, end_line)
            _check_end(end_value, dtstart, end_line)
            length = _place(end_value.value, end_value, provider) - start
        if length <= timedelta(0):
            raise RuleValidationError(
                "EVT-03", f"DTEND on line {end_line.line} is not after DTSTART"
            )
        return length
    if duration_line is not None:
        duration = parse_duration(duration_line.value, duration_line.line)
        if dtstart.is_date and not duration.is_whole_days:
            raise RuleValidationError(
                "EVT-06", "an all-day event needs a DURATION in days or weeks"
            )
        if duration.negative:
            raise RuleValidationError("EVT-03", "DURATION must not be negative")
        return duration
    return _ONE_DAY if dtstart.is_date else _NO_TIME


def _enum[E: Enum](component: Component, name: str, kind: type[E]) -> E | None:
    line = component.first(name)
    if line is None:
        return None
    try:
        return kind(ascii_upper(line.value.strip(" ")))
    except ValueError:
        raise RuleValidationError(
            "EVT-07", f"{name} on line {line.line} cannot be {line.value!r}"
        ) from None


def _recurrence_id(
    component: Component, provider: TimeZoneProvider
) -> tuple[Occurrence | None, bool]:
    line = component.first("RECURRENCE-ID")
    if line is None:
        return None, False
    with line.located():
        value = parse_date_value(line.value, line)
        if value.tzid is not None:
            provider.check_zone(value.tzid)
    scope = line.param("RANGE")
    if scope is not None and ascii_upper(scope) != "THISANDFUTURE":
        raise RuleValidationError(
            "RID-02", f"RECURRENCE-ID on line {line.line} cannot have RANGE={scope}"
        )
    return _place(value.value, value, provider), scope is not None


def parse_event(component: Component, *, provider: TimeZoneProvider | None = None) -> Event:
    if component.name != "VEVENT":
        raise ICalParseError(f"expected VEVENT, got {component.name}", line=component.line)
    zones = provider if provider is not None else ZoneInfoProvider()
    uid = component.first("UID")
    start_line = component.first("DTSTART")
    if uid is None or start_line is None:
        missing = "UID" if uid is None else "DTSTART"
        raise RuleValidationError("EVT-01", f"VEVENT on line {component.line} has no {missing}")
    dtstart = parse_date_value(start_line.value, start_line)
    if dtstart.tzid is not None:
        zones.check_zone(dtstart.tzid)
    start = _place(dtstart.value, dtstart, zones)
    collector = DateCollector(dtstart, zones)
    rdates = collector.values(component.properties, "RDATE")
    exdates = collector.values(component.properties, "EXDATE")
    summary = component.first("SUMMARY")
    recurrence_id, this_and_future = _recurrence_id(component, zones)
    return Event(
        uid=uid.text(),
        start=start,
        length=_length(component, dtstart, start, zones),
        summary=summary.text() if summary is not None else "",
        transparency=_enum(component, "TRANSP", Transparency) or Transparency.OPAQUE,
        status=_enum(component, "STATUS", EventStatus),
        recurrence=build_recurrence(component.properties, dtstart, zones),
        rdates=tuple(unique_sorted(_place(v, dtstart, zones) for v in rdates)),
        exdates=frozenset(_place(v, dtstart, zones) for v in exdates),
        tzid=dtstart.tzid,
        provider=zones if dtstart.tzid else None,
        line=component.line,
        recurrence_id=recurrence_id,
        this_and_future=this_and_future,
    )
