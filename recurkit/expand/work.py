from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


class WorkLimitExceeded(Exception):
    def __init__(self, limit: int):
        self.limit = limit
        super().__init__(f"more than {limit} periods were expanded")


@dataclass
class ExpandedPeriods:
    count: int = 0
    limit: int | None = None

    def add(self) -> None:
        self.count += 1
        if self.limit is not None and self.count > self.limit:
            raise WorkLimitExceeded(self.limit)


_active: ContextVar[tuple[ExpandedPeriods, ...]] = ContextVar("expanded_periods", default=())


@contextmanager
def count_expanded_periods(limit: int | None = None) -> Iterator[ExpandedPeriods]:
    counter = ExpandedPeriods(limit=limit)
    token = _active.set((*_active.get(), counter))
    try:
        yield counter
    finally:
        _active.reset(token)


def report_expanded_period() -> None:
    for counter in _active.get():
        counter.add()
