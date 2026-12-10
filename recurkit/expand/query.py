from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from datetime import datetime, time, timedelta

from recurkit.errors import BoundKindError, QueryError
from recurkit.expand.iterator import (
    Occurrence,
    ValidityCheck,
    effective_until,
    occurrences,
    require_floating,
)
from recurkit.expand.jump import can_jump, candidates
from recurkit.expand.subdaily import UNITS, bounded_interval
from recurkit.rule.model import Rule

_FIRST_SPAN = timedelta(days=8)
_FIRST_PERIODS = 8


def first_span(rule: Rule) -> timedelta:
    unit = UNITS.get(rule.freq)
    return _FIRST_SPAN if unit is None else unit * bounded_interval(rule) * _FIRST_PERIODS


def coerce_bound(rule: Rule, bound: Occurrence) -> Occurrence:
    require_floating(rule)
    dtstart = rule.require_dtstart()
    if not isinstance(dtstart, datetime):
        return bound.date() if isinstance(bound, datetime) else bound
    if not isinstance(bound, datetime):
        return datetime.combine(bound, time.min, tzinfo=dtstart.tzinfo)
    if (bound.tzinfo is None) != (dtstart.tzinfo is None):
        raise BoundKindError()
    return bound


def _before_or_at(value: Occurrence, bound: Occurrence, inclusive: bool) -> bool:
    return value <= bound if inclusive else value < bound


def _after_or_at(value: Occurrence, bound: Occurrence, inclusive: bool) -> bool:
    return value >= bound if inclusive else value > bound


def between(
    rule: Rule,
    start: Occurrence,
    end: Occurrence,
    *,
    inclusive: bool = True,
    is_valid: ValidityCheck | None = None,
    until: Occurrence | None = None,
) -> Iterator[Occurrence]:
    low, high = coerce_bound(rule, start), coerce_bound(rule, end)
    if high < low:
        raise QueryError("the end of the window is before its start")
    rule_bound = effective_until(rule, until)
    stop = high if rule_bound is None else min(rule_bound, high)
    return _window(candidates(rule, low, is_valid=is_valid, until=stop), low, high, inclusive)


def _window(
    values: Iterator[Occurrence], low: Occurrence, high: Occurrence, inclusive: bool
) -> Iterator[Occurrence]:
    for value in values:
        if not _before_or_at(value, high, inclusive):
            return
        if _after_or_at(value, low, inclusive):
            yield value


def after(
    rule: Rule,
    moment: Occurrence,
    *,
    inclusive: bool = False,
    is_valid: ValidityCheck | None = None,
    until: Occurrence | None = None,
) -> Occurrence | None:
    bound = coerce_bound(rule, moment)
    for value in candidates(rule, bound, is_valid=is_valid, until=until):
        if _after_or_at(value, bound, inclusive):
            return value
    return None


def last_value(values: Iterable[Occurrence]) -> Occurrence | None:
    last: Occurrence | None = None
    for value in values:
        last = value
    return last


def _back(bound: Occurrence, span: timedelta, earliest: Occurrence) -> Occurrence:
    try:
        return max(bound - span, earliest)
    except OverflowError:
        return earliest


def value_step(rule: Rule) -> timedelta | None:
    return first_span(rule) if rule.freq in UNITS else None


def last_in_windows(
    window: Callable[[Occurrence], Iterable[Occurrence]],
    earliest: Occurrence,
    bound: Occurrence,
    span: timedelta = _FIRST_SPAN,
    latest: Occurrence | None = None,
    step: timedelta | None = None,
) -> Occurrence | None:
    if bound < earliest:
        return None
    top = bound if latest is None else min(bound, latest)
    while True:
        low = _back(top, span, earliest)
        found = next(iter(window(low)), None)
        if found is not None:
            return last_value(window(_narrowed(window, found, bound, step)))
        if low == earliest:
            return None
        span *= 2


def _narrowed(
    window: Callable[[Occurrence], Iterable[Occurrence]],
    low: Occurrence,
    high: Occurrence,
    step: timedelta | None,
) -> Occurrence:
    if step is None or not isinstance(low, datetime) or not isinstance(high, datetime):
        return low
    while high - low > step:
        middle = low + (high - low) / 2
        if next(iter(window(middle)), None) is None:
            high = middle
        else:
            low = middle
    return low


def before(
    rule: Rule,
    moment: Occurrence,
    *,
    inclusive: bool = False,
    is_valid: ValidityCheck | None = None,
    until: Occurrence | None = None,
) -> Occurrence | None:
    bound = coerce_bound(rule, moment)
    if not can_jump(rule):
        walk = occurrences(rule, is_valid=is_valid, until=until)
        return last_value(_until_bound(walk, bound, inclusive))

    def window(low: Occurrence) -> Iterator[Occurrence]:
        values = between(rule, low, bound, is_valid=is_valid, until=until)
        return _until_bound(values, bound, inclusive)

    earliest = coerce_bound(rule, rule.require_dtstart())
    latest = effective_until(rule, until)
    return last_in_windows(window, earliest, bound, first_span(rule), latest, value_step(rule))


def _until_bound(
    values: Iterable[Occurrence], bound: Occurrence, inclusive: bool
) -> Iterator[Occurrence]:
    for value in values:
        if not _before_or_at(value, bound, inclusive):
            return
        yield value


def is_occurrence(rule: Rule, moment: Occurrence, *, is_valid: ValidityCheck | None = None) -> bool:
    return after(rule, moment, inclusive=True, is_valid=is_valid) == coerce_bound(rule, moment)
