import re
from datetime import datetime
from itertools import islice

from hypothesis import given, settings
from hypothesis import strategies as st

from recurkit import Rule, describe
from recurkit.expand import occurrences
from recurkit.rule.describe import MONTH_NAMES, WEEKDAY_NAMES, WORKDAYS
from tests.strategies import rule_texts

FREQUENCIES = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")


@settings(max_examples=300)
@given(
    text=st.sampled_from(FREQUENCIES).flatmap(lambda f: rule_texts(f, set_pos=True, wkst=True)),
    count=st.integers(2, 500),
)
def test_description_names_every_month_weekday_and_count(text: str, count: int) -> None:
    rule = Rule.parse(f"{text};COUNT={count}", datetime(2026, 1, 1, 8))
    description = describe(rule)
    assert description.endswith(f", {count} times")
    for month in rule.by_month:
        assert MONTH_NAMES[month - 1] in description
    weekdays = {item.weekday for item in rule.by_day}
    if weekdays and weekdays != WORKDAYS and len(weekdays) < 7:
        for weekday in weekdays:
            assert WEEKDAY_NAMES[weekday] in description


_CLOCK = re.compile(r"\d\d:\d\d(?::\d\d)?")
_DAY_SETS = ("MO,TU,WE,TH,FR", "MO,TU,WE,TH,FR,SA,SU", "SA,SU", "MO", "TU,FR")


@settings(max_examples=300)
@given(
    freq=st.sampled_from(FREQUENCIES),
    days=st.sampled_from(_DAY_SETS),
    hours=st.lists(st.integers(0, 23), min_size=1, max_size=3, unique=True),
    minutes=st.lists(st.integers(0, 59), max_size=2, unique=True),
    position=st.one_of(st.none(), st.sampled_from([1, 2, -1, -2])),
)
def test_description_names_the_times_of_day_the_rule_gives(
    freq: str, days: str, hours: list[int], minutes: list[int], position: int | None
) -> None:
    text = f"FREQ={freq};BYDAY={days};BYHOUR={','.join(map(str, hours))}"
    if minutes:
        text += ";BYMINUTE=" + ",".join(map(str, minutes))
    if position is not None:
        text += f";BYSETPOS={position}"
    rule = Rule.parse(text, datetime(2026, 1, 1, 8))
    description = describe(rule)
    values = [v for v in islice(occurrences(rule), 200) if isinstance(v, datetime)]
    if "keeping" in description or not values:
        return
    assert set(_CLOCK.findall(description)) == {f"{v:%H:%M}" for v in values}
