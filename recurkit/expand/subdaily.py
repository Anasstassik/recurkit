from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from math import gcd

from recurkit.calendar_math import DAYS_IN_GREGORIAN_CYCLE, next_allowed_month_start
from recurkit.expand.filters import (
    DayFilter,
    OrdinalScope,
    month_day_matches,
    month_matches,
    weekday_matches,
    year_day_matches,
)
from recurkit.expand.setpos import apply_set_pos
from recurkit.expand.work import report_expanded_period
from recurkit.rule.model import Frequency, Rule

UNITS = {
    Frequency.HOURLY: timedelta(hours=1),
    Frequency.MINUTELY: timedelta(minutes=1),
    Frequency.SECONDLY: timedelta(seconds=1),
}


def is_sub_daily(freq: Frequency) -> bool:
    return freq in UNITS


DAY_UNITS = {Frequency.HOURLY: 24, Frequency.MINUTELY: 24 * 60, Frequency.SECONDLY: 24 * 3600}
_CALENDAR_DAYS = (date.max - date.min).days + 1


def bounded_interval(rule: Rule) -> int:
    return min(rule.interval, DAY_UNITS[rule.freq] * _CALENDAR_DAYS)


@dataclass(frozen=True)
class TimeCycle:
    length: int
    residues: tuple[int, ...]

    def next_index(self, index: int) -> int | None:
        if not self.residues:
            return None
        base, rest = divmod(index, self.length)
        position = bisect_left(self.residues, rest)
        if position == len(self.residues):
            return (base + 1) * self.length + self.residues[0]
        return base * self.length + self.residues[position]


@dataclass(frozen=True)
class SubDailyPlan:
    freq: Frequency
    origin: datetime
    step: timedelta
    day_limits: tuple[DayFilter, ...]
    months: frozenset[int]
    times: tuple[tuple[int, int], ...]
    by_set_pos: tuple[int, ...]
    cycle: TimeCycle | None
    most: int

    def index_at(self, moment: datetime) -> int:
        return (moment - self.origin) // self.step

    def next_index(self, index: int) -> int | None:
        return index if self.cycle is None else self.cycle.next_index(index)

    def day_matches(self, day: date) -> bool:
        return all(check(day) for check in self.day_limits)

    def values_in(self, start: datetime) -> list[datetime]:
        if self.freq is Frequency.HOURLY:
            return [start.replace(minute=m, second=s) for m, s in self.times]
        if self.freq is Frequency.MINUTELY:
            return [start.replace(second=s) for s in sorted({s for _, s in self.times})]
        return [start]


def _matching_units(
    freq: Frequency, hours: frozenset[int], minutes: frozenset[int], seconds: frozenset[int]
) -> tuple[int, ...] | None:
    limits = [hours]
    if freq is not Frequency.HOURLY:
        limits.append(minutes)
    if freq is Frequency.SECONDLY:
        limits.append(seconds)
    if not any(limits):
        return None
    units = [0]
    for limit, size in zip(limits, (24, 60, 60), strict=False):
        allowed = sorted(limit) if limit else range(size)
        units = [unit * size + value for unit in units for value in allowed]
    return tuple(units)


@lru_cache(maxsize=256)
def time_cycle(day_units: int, offset: int, step: int, matches: tuple[int, ...]) -> TimeCycle:
    common = gcd(step, day_units)
    length = day_units // common
    inverse = pow(step // common, -1, length)
    residues = {
        (match - offset) // common * inverse % length
        for match in matches
        if (match - offset) % common == 0
    }
    return TimeCycle(length, tuple(sorted(residues)))


def _offset(origin: datetime, freq: Frequency) -> int:
    seconds = origin.hour * 3600 + origin.minute * 60 + origin.second
    return seconds * DAY_UNITS[freq] // DAY_UNITS[Frequency.SECONDLY]


def _values_per_period(freq: Frequency, times: tuple[tuple[int, int], ...]) -> int:
    if freq is Frequency.HOURLY:
        return len(times)
    if freq is Frequency.MINUTELY:
        return len({second for _, second in times})
    return 1


def _set_pos_reachable(rule: Rule, most: int) -> bool:
    return not rule.by_set_pos or any(abs(pos) <= most for pos in rule.by_set_pos)


def sub_daily_plan(rule: Rule) -> SubDailyPlan:
    start = rule.require_dtstart()
    dtstart = start if isinstance(start, datetime) else datetime.combine(start, time())
    origin = dtstart.replace(microsecond=0)
    if rule.freq is not Frequency.SECONDLY:
        origin = origin.replace(second=0)
    if rule.freq is Frequency.HOURLY:
        origin = origin.replace(minute=0)
    hours, minutes, seconds = (frozenset(p) for p in (rule.by_hour, rule.by_minute, rule.by_second))
    matches = _matching_units(rule.freq, hours, minutes, seconds)
    cycle = None
    times = tuple(sorted({(t.minute, t.second) for t in rule.times_of_day()}))
    most = _values_per_period(rule.freq, times)
    if not _set_pos_reachable(rule, most):
        cycle = TimeCycle(1, ())
    elif matches is not None:
        units = DAY_UNITS[rule.freq]
        cycle = time_cycle(units, _offset(origin, rule.freq), bounded_interval(rule), matches)
    return SubDailyPlan(
        freq=rule.freq,
        origin=origin,
        step=UNITS[rule.freq] * bounded_interval(rule),
        day_limits=_day_limits(rule),
        months=frozenset(rule.by_month),
        times=times,
        by_set_pos=tuple(sorted(set(rule.by_set_pos))),
        cycle=cycle,
        most=most,
    )


def _day_limits(rule: Rule) -> tuple[DayFilter, ...]:
    weekdays = frozenset(item.weekday for item in rule.by_day)
    checks: list[DayFilter] = []
    if rule.by_month:
        checks.append(lambda day: month_matches(day, frozenset(rule.by_month)))
    if rule.by_year_day:
        checks.append(lambda day: year_day_matches(day, rule.by_year_day))
    if rule.by_month_day:
        checks.append(lambda day: month_day_matches(day, rule.by_month_day))
    if weekdays:
        checks.append(lambda day: weekday_matches(day, weekdays, (), OrdinalScope.MONTH))
    return tuple(checks)


def _cycle_days(plan: SubDailyPlan) -> int:
    step_seconds = int(plan.step.total_seconds())
    gregorian_seconds = DAYS_IN_GREGORIAN_CYCLE * 86_400
    return DAYS_IN_GREGORIAN_CYCLE * (step_seconds // gcd(step_seconds, gregorian_seconds))


def _any_day_in_cycle(plan: SubDailyPlan, start_day: date) -> bool:
    day: date | None = start_day
    while day is not None and (day - start_day).days <= DAYS_IN_GREGORIAN_CYCLE:
        if plan.day_matches(day):
            return True
        day = _next_day(plan, day)
    return False


def sub_daily_values(
    plan: SubDailyPlan, first_index: int, bound: date | None
) -> Iterator[datetime]:
    index = plan.next_index(max(first_index, 0))
    matched: date | None = None
    saw_match = False
    cycle_days = _cycle_days(plan)
    while index is not None:
        try:
            start = plan.origin + plan.step * index
        except OverflowError:
            return
        if bound is not None and _after(start, bound):
            return
        report_expanded_period()
        if matched is None:
            matched = start.date()
        if not plan.day_matches(start.date()):
            following = _next_day(plan, start.date())
            if following is None:
                return
            span = (following - matched).days
            if span > cycle_days:
                return
            if (
                not saw_match
                and span > DAYS_IN_GREGORIAN_CYCLE
                and not _any_day_in_cycle(plan, matched)
            ):
                return
            index = plan.next_index(max(index + 1, _first_index_on(plan, following)))
            continue
        matched, saw_match = start.date(), True
        values = plan.values_in(start)
        assert len(values) <= plan.most
        yield from apply_set_pos(values, plan.by_set_pos)
        index = plan.next_index(index + 1)


def _next_day(plan: SubDailyPlan, day: date) -> date | None:
    if plan.months and day.month not in plan.months:
        return next_allowed_month_start(day, plan.months)
    return None if day == date.max else day + timedelta(days=1)


def _first_index_on(plan: SubDailyPlan, day: date) -> int:
    midnight = datetime.combine(day, time(), tzinfo=plan.origin.tzinfo)
    return -((plan.origin - midnight) // plan.step)


def _after(start: datetime, bound: date) -> bool:
    if isinstance(bound, datetime):
        return start > bound
    return start.date() > bound
