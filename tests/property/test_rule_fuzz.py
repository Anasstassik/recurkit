from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import islice

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from recurkit import RecurKitError, RecurrenceSet, Rule, RuleSyntaxError, Weekday, WeekdayNum
from recurkit.expand import count_expanded_periods
from recurkit.rule import Frequency, RuleParts, parse_rrule, validate
from tests.strategies import dtstarts, rule_texts

TOKENS = [
    "FREQ=",
    "DAILY",
    "WEEKLY",
    "MONTHLY",
    "YEARLY",
    "HOURLY",
    "INTERVAL=",
    "COUNT=",
    "UNTIL=",
    "BYMONTH=",
    "BYMONTHDAY=",
    "BYDAY=",
    "BYSETPOS=",
    "WKST=",
    "BYHOUR=",
    "BYWEEKNO=",
    "BYYEARDAY=",
    "MO",
    "TU",
    "-1FR",
    "2TU",
    "+3",
    "-0",
    "0",
    "1",
    "12",
    "31",
    "366",
    "99999999999",
    "20261231",
    "20261231T235959",
    "20260230",
    "T",
    "Z",
    ";",
    ",",
    "=",
    " ",
    "RRULE:",
]


@settings(max_examples=300)
@given(text=st.text(max_size=60))
def test_arbitrary_text_gives_rule_or_library_error(text: str) -> None:
    try:
        rule = Rule.parse(text, dtstart=datetime(2026, 1, 1, 9))
    except RecurKitError:
        return
    assert isinstance(rule, Rule)


@settings(max_examples=300)
@given(pieces=st.lists(st.sampled_from(TOKENS), max_size=14))
def test_token_soup_gives_rule_or_library_error(pieces: list[str]) -> None:
    try:
        rule = Rule.parse("".join(pieces), dtstart=date(2026, 1, 1))
    except RecurKitError:
        return
    assert rule.to_text().startswith("FREQ=")


ints = st.integers
weekday_nums = st.builds(
    WeekdayNum,
    st.sampled_from(list(Weekday)),
    st.one_of(st.none(), ints(1, 53), ints(-53, -1)),
)
untils = st.one_of(
    st.none(),
    st.dates(date(1900, 1, 1), date(2100, 12, 31)),
    st.datetimes(datetime(1900, 1, 1), datetime(2100, 1, 1)).map(
        lambda d: d.replace(microsecond=0)
    ),
    st.datetimes(datetime(1900, 1, 1), datetime(2100, 1, 1)).map(
        lambda d: d.replace(microsecond=0, tzinfo=UTC)
    ),
)
rules = st.builds(
    RuleParts,
    freq=st.sampled_from(list(Frequency)),
    interval=ints(1, 1000),
    count=st.one_of(st.none(), ints(1, 10_000)),
    until=untils,
    by_month=st.lists(ints(1, 12), max_size=3).map(tuple),
    by_week_no=st.lists(st.one_of(ints(1, 53), ints(-53, -1)), max_size=2).map(tuple),
    by_year_day=st.lists(st.one_of(ints(1, 366), ints(-366, -1)), max_size=2).map(tuple),
    by_month_day=st.lists(st.one_of(ints(1, 31), ints(-31, -1)), max_size=3).map(tuple),
    by_day=st.lists(weekday_nums, max_size=3).map(tuple),
    by_set_pos=st.lists(st.one_of(ints(1, 366), ints(-366, -1)), max_size=2).map(tuple),
    wkst=st.sampled_from(list(Weekday)),
    by_hour=st.lists(ints(0, 23), max_size=2).map(tuple),
    by_minute=st.lists(ints(0, 59), max_size=2).map(tuple),
    by_second=st.lists(ints(0, 59), max_size=2).map(tuple),
)


@given(rule=rules)
def test_to_text_roundtrips_through_parser(rule: RuleParts) -> None:
    assert parse_rrule(rule.to_text()) == rule


FOREIGN_DIGITS = ("\u0663", "\uff12", "\u0967", "\u09e9", "\u1813")
valid_texts = st.tuples(
    st.sampled_from(("DAILY", "WEEKLY", "MONTHLY", "YEARLY")).flatmap(rule_texts),
    st.integers(1, 500),
).map(lambda pair: f"{pair[0]};COUNT={pair[1]}")


@given(text=valid_texts, pick=st.integers(0, 1000), digit=st.sampled_from(FOREIGN_DIGITS))
def test_a_digit_from_another_script_makes_a_valid_rule_a_syntax_error(
    text: str, pick: int, digit: str
) -> None:
    try:
        parse_rrule(text)
    except RecurKitError:
        assume(False)
    positions = [i for i, char in enumerate(text) if char.isascii() and char.isdigit()]
    at = positions[pick % len(positions)]
    try:
        parse_rrule(text[:at] + digit + text[at + 1 :])
    except RuleSyntaxError:
        return
    raise AssertionError(f"accepted {text[:at] + digit + text[at + 1 :]!r}")


LOOKALIKES = {"I": "\u0131", "S": "\u017f"}
FOREIGN_BLANKS = ("\u00a0", "\u2003", "\u3000", "\n", "\t")


@given(text=valid_texts, pick=st.integers(0, 1000))
def test_a_letter_that_only_uppercases_to_ascii_makes_a_valid_rule_a_syntax_error(
    text: str, pick: int
) -> None:
    try:
        parse_rrule(text)
    except RecurKitError:
        assume(False)
    positions = [i for i, char in enumerate(text) if char in LOOKALIKES]
    assume(positions)
    at = positions[pick % len(positions)]
    changed = text[:at] + LOOKALIKES[text[at]] + text[at + 1 :]
    assert changed.upper() == text.upper()
    with pytest.raises(RuleSyntaxError):
        parse_rrule(changed)


@given(text=valid_texts, data=st.data(), blank=st.sampled_from(FOREIGN_BLANKS))
def test_white_space_other_than_a_space_inside_a_valid_rule_is_a_syntax_error(
    text: str, data: st.DataObject, blank: str
) -> None:
    try:
        parse_rrule(text)
    except RecurKitError:
        assume(False)
    last = len(text) if not blank.isascii() else len(text) - 1
    at = data.draw(st.integers(1, last))
    with pytest.raises(RuleSyntaxError):
        parse_rrule(text[:at] + blank + text[at:])


@given(parts=rules, dtstart=dtstarts)
@example(parts=RuleParts(freq=Frequency.SECONDLY, by_second=(0,)), dtstart=datetime(2000, 1, 1))
@example(parts=RuleParts(freq=Frequency.MINUTELY, by_minute=(0,)), dtstart=datetime(2000, 1, 1))
@example(
    parts=RuleParts(freq=Frequency.SECONDLY, interval=2, by_second=(1,)),
    dtstart=datetime(2000, 1, 1),
)
@example(
    parts=RuleParts(freq=Frequency.MINUTELY, interval=2, by_minute=(1,)),
    dtstart=datetime(2000, 1, 1),
)
@example(
    parts=RuleParts(freq=Frequency.HOURLY, interval=2, by_hour=(1,)), dtstart=datetime(2000, 1, 1)
)
@example(
    parts=RuleParts(freq=Frequency.MINUTELY, interval=60, by_minute=(30,)),
    dtstart=datetime(2000, 1, 1),
)
@example(
    parts=RuleParts(freq=Frequency.HOURLY, interval=24, by_hour=(5,)), dtstart=datetime(2000, 1, 1)
)
@example(
    parts=RuleParts(
        freq=Frequency.SECONDLY, interval=59, by_hour=(0,), by_minute=(0,), by_second=(1,)
    ),
    dtstart=datetime(2000, 1, 1),
)
@example(
    parts=RuleParts(freq=Frequency.SECONDLY, by_month_day=(1,), by_set_pos=(190,)),
    dtstart=datetime(2000, 1, 1),
)
def test_pp5_generated_parts_give_values_or_a_recurkit_error(
    parts: RuleParts, dtstart: datetime
) -> None:
    try:
        rule = validate(replace(parts, dtstart=dtstart))
    except RecurKitError:
        return
    rset = RecurrenceSet(rule)
    with count_expanded_periods() as work:
        window = list(islice(rset.between(dtstart, dtstart + timedelta(days=366)), 20))
        assert window == sorted(set(window))
    assert work.count <= 3 * 366
