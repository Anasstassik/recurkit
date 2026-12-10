from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from math import gcd
from typing import Literal, NamedTuple

from recurkit.calendar_math import MONTHS_IN_YEAR, Weekday
from recurkit.rule.model import Frequency, Rule, WeekdayNum

_PERIOD_DAYS = {
    Frequency.DAILY: 1,
    Frequency.WEEKLY: 7,
    Frequency.MONTHLY: 31,
    Frequency.YEARLY: 366,
}
_WEEKDAY_REPEATS = {
    Frequency.DAILY: 1,
    Frequency.WEEKLY: 1,
    Frequency.MONTHLY: 5,
    Frequency.YEARLY: 53,
}
_MONTH_DAY_REPEATS = {Frequency.DAILY: 1, Frequency.MONTHLY: 1, Frequency.YEARLY: 12}


DayFrequency = Literal[Frequency.YEARLY, Frequency.MONTHLY, Frequency.WEEKLY, Frequency.DAILY]


def day_frequency(freq: Frequency) -> DayFrequency:
    match freq:
        case Frequency.YEARLY | Frequency.MONTHLY | Frequency.WEEKLY | Frequency.DAILY:
            return freq
    raise ValueError(f"{freq.value} has no day-level plan")


class NthWeekday(NamedTuple):
    weekday: Weekday
    n: int


@dataclass(frozen=True)
class ExpansionPlan:
    freq: DayFrequency
    interval: int
    start: date
    first: date | datetime
    times: tuple[time, ...]
    by_month: frozenset[int]
    by_week_no: tuple[int, ...]
    by_year_day: tuple[int, ...]
    by_month_day: tuple[int, ...]
    weekdays: frozenset[Weekday]
    nth_weekdays: tuple[NthWeekday, ...]
    by_set_pos: tuple[int, ...]
    wkst: Weekday

    @property
    def has_by_day(self) -> bool:
        return bool(self.weekdays or self.nth_weekdays)

    def days_per_period(self) -> int:
        bounds = [_PERIOD_DAYS[self.freq]]
        by_day = self._by_day_days()
        if by_day is not None:
            bounds.append(by_day)
        if self.by_month_day and self.freq in _MONTH_DAY_REPEATS:
            bounds.append(len(self.by_month_day) * _MONTH_DAY_REPEATS[self.freq])
        if self.by_year_day and self.freq is Frequency.YEARLY:
            bounds.append(len(self.by_year_day))
        return min(bounds)

    def _by_day_days(self) -> int | None:
        if not self.has_by_day:
            return None
        plain = len(self.weekdays) * _WEEKDAY_REPEATS[self.freq]
        if not self.nth_weekdays:
            return plain
        if self.freq is Frequency.MONTHLY:
            return plain + len(self.nth_weekdays)
        if self.freq is Frequency.YEARLY and not self.by_week_no:
            return plain + len(self.nth_weekdays) * max(len(self.by_month), 1)
        return None

    def values_per_period(self) -> int:
        return self.days_per_period() * max(len(self.times), 1)

    def set_pos_reachable(self) -> bool:
        most = self.values_per_period()
        return not self.by_set_pos or any(abs(pos) <= most for pos in self.by_set_pos)

    def months_reachable(self) -> bool:
        if self.freq is not Frequency.MONTHLY or not self.by_month:
            return True
        cycle = gcd(self.interval, MONTHS_IN_YEAR)
        return any((month - self.start.month) % cycle == 0 for month in self.by_month)

    def reachable(self) -> bool:
        return self.set_pos_reachable() and self.months_reachable()

    def values_on(self, day: date) -> list[date | datetime]:
        if not self.times:
            return [day]
        return [datetime.combine(day, moment) for moment in self.times]


def split_by_day(
    by_day: tuple[WeekdayNum, ...],
) -> tuple[frozenset[Weekday], tuple[NthWeekday, ...]]:
    plain = frozenset(item.weekday for item in by_day if item.n is None)
    numbered = {NthWeekday(item.weekday, item.n) for item in by_day if item.n is not None}
    return plain, tuple(sorted(numbered, key=lambda item: (item.weekday.value, item.n)))


def plan_for(rule: Rule) -> ExpansionPlan:
    dtstart = rule.require_dtstart()
    start = dtstart.date() if isinstance(dtstart, datetime) else dtstart

    by_month = set(rule.by_month)
    by_month_day = tuple(rule.by_month_day)
    weekdays, nth_weekdays = split_by_day(rule.by_day)
    has_by_day = bool(rule.by_day)

    if rule.freq is Frequency.WEEKLY and not has_by_day:
        weekdays = frozenset({Weekday.of(start)})
    elif rule.freq is Frequency.MONTHLY and not has_by_day and not by_month_day:
        by_month_day = (start.day,)
    elif rule.freq is Frequency.YEARLY and not (
        has_by_day or by_month_day or rule.by_week_no or rule.by_year_day
    ):
        if not by_month:
            by_month = {start.month}
        by_month_day = (start.day,)

    return ExpansionPlan(
        freq=day_frequency(rule.freq),
        interval=rule.interval,
        start=start,
        first=dtstart,
        times=rule.times_of_day(),
        by_month=frozenset(by_month),
        by_week_no=tuple(sorted(set(rule.by_week_no))),
        by_year_day=tuple(sorted(set(rule.by_year_day))),
        by_month_day=tuple(sorted(set(by_month_day))),
        weekdays=weekdays,
        nth_weekdays=nth_weekdays,
        by_set_pos=tuple(sorted(set(rule.by_set_pos))),
        wkst=rule.wkst,
    )
