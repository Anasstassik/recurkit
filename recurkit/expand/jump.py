from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, time

from recurkit import calendar_math as cm
from recurkit.expand.defaults import ExpansionPlan, plan_for
from recurkit.expand.filters import limits_for
from recurkit.expand.iterator import (
    Occurrence,
    ValidityCheck,
    effective_until,
    finish,
    occurrences,
    period_occurrences,
    require_floating,
)
from recurkit.expand.periods import Period, first_step_ending_at_or_after, period_at
from recurkit.expand.subdaily import is_sub_daily, sub_daily_plan, sub_daily_values
from recurkit.rule.model import Frequency, Rule


def can_jump(rule: Rule) -> bool:
    return rule.count is None


def _months_of(period: Period) -> set[int]:
    if period.first.year != period.last.year:
        return {period.first.month, period.last.month}
    return set(range(period.first.month, period.last.month + 1))


def next_allowed_month_start(after_day: date, by_month: frozenset[int]) -> date | None:
    year, month = after_day.year, after_day.month
    for _ in range(cm.MONTHS_IN_YEAR):
        if year == cm.MAX_YEAR and month == cm.MONTHS_IN_YEAR:
            return None
        year, month = cm.add_months(year, month, 1)
        if month in by_month:
            return date(year, month, 1)
    return None


def next_productive_step(plan: ExpansionPlan, step: int, limit: date | None = None) -> int | None:
    if not plan.by_month or plan.freq is Frequency.YEARLY:
        return step
    while (period := period_at(plan, step)) is not None:
        if limit is not None and period.first > limit:
            return None
        if _months_of(period) & plan.by_month:
            return step
        target = next_allowed_month_start(period.last, plan.by_month)
        if target is None:
            return None
        step = first_step_ending_at_or_after(plan, target)
    return None


def occurrences_from(
    rule: Rule,
    start: Occurrence,
    *,
    is_valid: ValidityCheck | None = None,
    until: Occurrence | None = None,
) -> Iterator[Occurrence]:
    require_floating(rule)
    if not can_jump(rule):
        raise ValueError("a rule with COUNT must be iterated from DTSTART")
    bound = effective_until(rule, until)
    if is_sub_daily(rule.freq):
        return _sub_daily_from(rule, start, is_valid, bound)
    return _day_values_from(rule, start, is_valid, bound)


def _sub_daily_from(
    rule: Rule, start: Occurrence, is_valid: ValidityCheck | None, bound: Occurrence | None
) -> Iterator[Occurrence]:
    plan = sub_daily_plan(rule)
    moment = start if isinstance(start, datetime) else datetime.combine(start, time())
    values = sub_daily_values(plan, plan.index_at(max(moment, plan.origin)), bound)
    return finish(values, rule.require_dtstart(), is_valid, bound, None)


def _day_values_from(
    rule: Rule, start: Occurrence, is_valid: ValidityCheck | None, bound: Occurrence | None
) -> Iterator[Occurrence]:
    plan = plan_for(rule)
    bound_day = bound.date() if isinstance(bound, datetime) else bound
    start_day = start.date() if isinstance(start, datetime) else start
    if not plan.set_pos_reachable():
        return
    limits = limits_for(plan)
    step: int | None = first_step_ending_at_or_after(plan, max(start_day, plan.start))
    while step is not None:
        step = next_productive_step(plan, step, bound_day)
        period = period_at(plan, step) if step is not None else None
        if step is None or period is None:
            return
        if bound_day is not None and period.first > bound_day:
            return
        for value in period_occurrences(plan, period, limits):
            if value < plan.first:
                continue
            if bound is not None and value > bound:
                return
            if is_valid is None or is_valid(value):
                yield value
        step += 1


def candidates(
    rule: Rule,
    start: Occurrence | None = None,
    *,
    is_valid: ValidityCheck | None = None,
    until: Occurrence | None = None,
) -> Iterator[Occurrence]:
    if start is not None and can_jump(rule):
        return occurrences_from(rule, start, is_valid=is_valid, until=until)
    return occurrences(rule, is_valid=is_valid, until=until)
