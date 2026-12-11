from datetime import UTC, datetime, timedelta
from itertools import islice
from zoneinfo import ZoneInfo

import pytest

from recurkit.ical import parse_recurrence
from tests.rfc_examples.data import EXAMPLES, RfcExample
from tests.values import moments


def _ics(example: RfcExample) -> str:
    lines = [f"DTSTART;TZID={example.tzid}:{example.dtstart}T090000", f"RRULE:{example.rule}"]
    if example.exdates:
        lines.append(
            f"EXDATE;TZID={example.tzid}:" + ",".join(f"{d}T090000" for d in example.exdates)
        )
    return "\r\n".join(lines)


def _pairs(values: list[datetime]) -> list[tuple[datetime, timedelta | None]]:
    return [(value.replace(tzinfo=None), value.utcoffset()) for value in values]


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e.title)
def test_rfc_examples_as_ics_text_in_new_york(example: RfcExample) -> None:
    rset = parse_recurrence(_ics(example))
    zone = ZoneInfo(example.tzid)
    expected = [
        value.replace(tzinfo=zone).astimezone(UTC).astimezone(zone)
        for value in example.expected_datetimes()
    ]
    found = moments(islice(rset, len(expected) + 1))
    assert _pairs(found[: len(expected)]) == _pairs(expected)
    assert [v.astimezone(UTC) for v in found[: len(expected)]] == [
        e.astimezone(UTC) for e in expected
    ]
    if not rset.rule.is_infinite:
        assert len(found) == len(expected)


def test_rfc_rdate_and_exdate_property_examples() -> None:
    text = "\r\n".join(
        [
            "DTSTART;TZID=America/New_York:19970714T083000",
            "RRULE:FREQ=WEEKLY;COUNT=3",
            "RDATE:19970714T123000Z",
            "RDATE;TZID=America/New_York:19970714T083000",
            "RDATE;VALUE=DATE-TIME:19970101T180000Z,19970120T070000Z",
            "EXDATE:19970721T123000Z",
        ]
    )
    est = timedelta(hours=-5)
    edt = timedelta(hours=-4)
    found = moments(parse_recurrence(text))
    assert _pairs(found) == [
        (datetime(1997, 1, 1, 13), est),
        (datetime(1997, 1, 20, 2), est),
        (datetime(1997, 7, 14, 8, 30), edt),
        (datetime(1997, 7, 28, 8, 30), edt),
    ]
