from datetime import UTC, datetime
from itertools import islice
from zoneinfo import ZoneInfo

import pytest

from recurkit import RecurrenceSet, Rule
from tests.rfc_examples.data import EXAMPLES, RfcExample
from tests.values import moments


def _by_freq(freq: str) -> list[RfcExample]:
    return [example for example in EXAMPLES if example.freq == freq]


def _zoned_expected(example: RfcExample) -> list[datetime]:
    zone = ZoneInfo(example.tzid)
    return [
        value.replace(tzinfo=zone).astimezone(UTC).astimezone(zone)
        for value in example.expected_datetimes()
    ]


def _check(example: RfcExample) -> None:
    rule = Rule.parse(example.rule, dtstart=example.start, tzid=example.tzid)
    expected = _zoned_expected(example)
    values = RecurrenceSet(rule).occurrences()
    if rule.is_infinite:
        values = islice(values, len(expected))
    found = moments(values)
    assert [(v.replace(tzinfo=None), v.utcoffset()) for v in found] == [
        (e.replace(tzinfo=None), e.utcoffset()) for e in expected
    ]
    assert [v.astimezone(UTC) for v in found] == [e.astimezone(UTC) for e in expected]


@pytest.mark.parametrize("example", _by_freq("DAILY"), ids=lambda e: e.title)
def test_rfc_daily_examples(example: RfcExample) -> None:
    _check(example)


@pytest.mark.parametrize("example", _by_freq("WEEKLY"), ids=lambda e: e.title)
def test_rfc_weekly_examples(example: RfcExample) -> None:
    _check(example)


@pytest.mark.parametrize("example", _by_freq("MONTHLY"), ids=lambda e: e.title)
def test_rfc_monthly_examples(example: RfcExample) -> None:
    _check(example)


@pytest.mark.parametrize("example", _by_freq("YEARLY"), ids=lambda e: e.title)
def test_rfc_yearly_examples(example: RfcExample) -> None:
    _check(example)


@pytest.mark.parametrize("example", _by_freq("HOURLY"), ids=lambda e: e.title)
def test_rfc_hourly_examples(example: RfcExample) -> None:
    _check(example)


@pytest.mark.parametrize("example", _by_freq("MINUTELY"), ids=lambda e: e.title)
def test_rfc_minutely_examples(example: RfcExample) -> None:
    _check(example)


def test_rfc_examples_are_all_42_of_section_3_8_5_3() -> None:
    assert len(EXAMPLES) == 42
    assert len({example.title for example in EXAMPLES}) == 42
