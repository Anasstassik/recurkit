from collections.abc import Iterator
from datetime import date, datetime, timedelta

from hypothesis import given
from hypothesis import strategies as st

from recurkit import Rule
from recurkit.expand import between

_CODES = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_REPEATS = {"WEEKLY": 1, "MONTHLY": 5, "YEARLY": 53}
_YEARS = {"WEEKLY": 1, "MONTHLY": 2, "YEARLY": 12}


def _periods(freq: str, first: date, last: date) -> Iterator[list[date]]:
    if freq == "WEEKLY":
        start = first - timedelta(days=first.weekday())
    elif freq == "MONTHLY":
        start = first.replace(day=1)
    else:
        start = first.replace(month=1, day=1)
    while start <= last:
        if freq == "WEEKLY":
            end = start + timedelta(days=7)
        elif freq == "MONTHLY":
            end = date(start.year + start.month // 12, start.month % 12 + 1, 1)
        else:
            end = date(start.year + 1, 1, 1)
        yield [start + timedelta(days=n) for n in range((end - start).days)]
        start = end


def _picked(days: list[date], position: int) -> list[date]:
    index = position - 1 if position > 0 else position
    return [days[index]] if abs(position) <= len(days) else []


@st.composite
def _set_pos_rules(draw: st.DrawFn) -> tuple[str, str, set[int], set[int], int]:
    freq = draw(st.sampled_from(sorted(_REPEATS)))
    weekdays = draw(st.sets(st.integers(0, 6), min_size=1, max_size=3))
    months = draw(st.one_of(st.just(set()), st.sets(st.integers(1, 12), min_size=1, max_size=4)))
    most = _REPEATS[freq] * len(weekdays)
    size = draw(
        st.one_of(
            st.sampled_from([most - 1, most, most + 1]).filter(lambda k: k > 0),
            st.integers(1, most + 1),
        )
    )
    position = size * draw(st.sampled_from([1, -1]))
    parts = [f"FREQ={freq}", "BYDAY=" + ",".join(_CODES[d] for d in sorted(weekdays))]
    if months:
        parts.append("BYMONTH=" + ",".join(map(str, sorted(months))))
    parts.append(f"BYSETPOS={position}")
    return ";".join(parts), freq, weekdays, months, position


@given(rule=_set_pos_rules(), first=st.dates(date(2000, 1, 1), date(2040, 12, 31)))
def test_rrule_22_set_pos_picks_the_kth_value_of_every_period(
    rule: tuple[str, str, set[int], set[int], int], first: date
) -> None:
    text, freq, weekdays, months, position = rule
    dtstart = datetime.combine(first, datetime.min.time()).replace(hour=9)
    end = dtstart + timedelta(days=366 * _YEARS[freq])
    expected = [
        datetime.combine(day, dtstart.time())
        for period in _periods(freq, first, end.date())
        for day in _picked(
            [d for d in period if d.weekday() in weekdays and (not months or d.month in months)],
            position,
        )
    ]
    expected = [value for value in expected if dtstart < value <= end]
    found = [v for v in between(Rule.parse(text, dtstart=dtstart), dtstart, end) if v > dtstart]
    assert found == expected


@st.composite
def _hourly_set_pos_rules(draw: st.DrawFn) -> tuple[str, list[int], list[int], int]:
    minutes = sorted(draw(st.sets(st.integers(0, 59), min_size=1, max_size=4)))
    seconds = sorted(draw(st.sets(st.integers(0, 59), min_size=1, max_size=4)))
    most = len(minutes) * len(seconds)
    size = draw(
        st.one_of(
            st.sampled_from([most - 1, most, most + 1]).filter(lambda k: k > 0),
            st.integers(1, most + 1),
        )
    )
    position = size * draw(st.sampled_from([1, -1]))
    text = (
        f"FREQ=HOURLY;BYMINUTE={','.join(map(str, minutes))}"
        f";BYSECOND={','.join(map(str, seconds))};BYSETPOS={position}"
    )
    return text, minutes, seconds, position


@given(
    rule=_hourly_set_pos_rules(),
    dtstart=st.datetimes(datetime(2000, 1, 1), datetime(2040, 12, 31)).map(
        lambda d: d.replace(microsecond=0)
    ),
)
def test_rrule_29_hourly_set_pos_picks_the_kth_second_of_every_hour(
    rule: tuple[str, list[int], list[int], int], dtstart: datetime
) -> None:
    text, minutes, seconds, position = rule
    origin = dtstart.replace(minute=0, second=0)
    end = origin + timedelta(hours=6)
    expected: list[datetime] = []
    for step in range(7):
        hour = origin + timedelta(hours=step)
        candidates = [hour.replace(minute=m, second=s) for m in minutes for s in seconds]
        index = position - 1 if position > 0 else position
        picked = [candidates[index]] if abs(position) <= len(candidates) else []
        expected.extend(v for v in picked if dtstart <= v <= end)
    assert list(between(Rule.parse(text, dtstart=dtstart), dtstart, end)) == expected
