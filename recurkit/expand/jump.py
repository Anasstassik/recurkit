from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, time

from recurkit.expand.defaults import plan_for
from recurkit.expand.iterator import (
    Occurrence,
    ValidityCheck,
    effective_until,
    finish,
    occurrences,
    productive_periods,
    require_floating,
)
from recurkit.expand.periods import (
    first_step_ending_at_or_after,
)
from recurkit.expand.subdaily import is_sub_daily, sub_daily_plan, sub_daily_values
from recurkit.rule.model import Rule


def can_jump(rule: Rule) -> bool:
    return rule.count is None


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
    if not plan.reachable():
        return
    first = first_step_ending_at_or_after(plan, max(start_day, plan.start))
    for values in productive_periods(plan, first, bound_day):
        for value in values:
            if value < plan.first:
                continue
            if bound is not None and value > bound:
                return
            if is_valid is None or is_valid(value):
                yield value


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
