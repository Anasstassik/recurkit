from collections.abc import Iterator
from datetime import datetime

import pytest

from recurkit import RecurrenceSet, Rule
from recurkit.expand import ExpandedPeriods, count_expanded_periods
from recurkit.timezones import FakeProvider
from tests.values import moment

pytestmark = pytest.mark.perf

FAR = datetime(2026, 6, 10, 12)


@pytest.fixture
def periods() -> Iterator[ExpandedPeriods]:
    with count_expanded_periods() as counter:
        yield counter


@pytest.mark.parametrize("tzid", [None, "Fake/EasternEurope"], ids=["floating", "zoned"])
def test_set_after_starts_at_its_bound(periods: ExpandedPeriods, tzid: str | None) -> None:
    rule = Rule.parse("FREQ=DAILY", datetime(1990, 1, 1, 9), tzid)
    rset = RecurrenceSet(rule, provider=FakeProvider() if tzid else None)
    assert moment(rset.after(FAR)).replace(tzinfo=None) == datetime(2026, 6, 11, 9)
    assert periods.count <= 4


def test_set_before_walks_only_up_to_its_bound_for_count(periods: ExpandedPeriods) -> None:
    rule = Rule.parse("FREQ=DAILY;COUNT=20000", datetime(1990, 1, 1, 9))
    assert RecurrenceSet(rule).before(datetime(1990, 1, 5)) == datetime(1990, 1, 4, 9)
    assert periods.count <= 6


def test_set_before_without_count_looks_back_in_windows(periods: ExpandedPeriods) -> None:
    rule = Rule.parse("FREQ=DAILY", datetime(1990, 1, 1, 9))
    assert RecurrenceSet(rule).before(FAR) == datetime(2026, 6, 10, 9)
    assert periods.count <= 12
