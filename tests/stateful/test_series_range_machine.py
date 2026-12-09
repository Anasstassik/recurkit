from datetime import UTC, date, datetime, time, timedelta

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule

from recurkit import RecurrenceSet, Series, parse_ics
from recurkit.expand import Occurrence
from recurkit.ical import format_calendar
from recurkit.series import load_series, split
from tests.stateful.range_model import Change, Clock, Range, RangeModel, Row
from tests.values import moment

KINDS = ("floating", "utc", "Europe/Kyiv", "America/New_York")
DAYS = (date(2026, 3, 26), date(2026, 10, 22), date(2026, 3, 5), date(2026, 10, 29))
TIMES = (time(9), time(1, 30), time(3, 30), time(22, 30))
RULES = (
    "FREQ=DAILY;COUNT=8",
    "FREQ=DAILY;INTERVAL=2;COUNT=6",
    "FREQ=WEEKLY;BYDAY=MO,TH,SA;COUNT=7",
)
picks = st.integers(0, 1000)
shifts = st.integers(-96, 96).map(lambda quarters: timedelta(minutes=15 * quarters))


def _instant(value: Occurrence) -> datetime:
    found = moment(value)
    return found.astimezone(UTC) if found.tzinfo is not None else found


def _line(clock: Clock, name: str, value: datetime, params: str = "") -> str:
    if clock.kind == "floating":
        return f"{name}{params}:{clock.text(value)}"
    if clock.kind == "utc":
        return f"{name}{params}:{clock.text(value)}Z"
    return f"{name}{params};TZID={clock.kind}:{clock.text(value)}"


def _calendar(*blocks: list[str]) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:x"]
    for block in blocks:
        lines += ["BEGIN:VEVENT", "UID:s0", *block, "END:VEVENT"]
    return "\n".join([*lines, "END:VCALENDAR"])


def _series(text: str) -> dict[str, Series]:
    return load_series(parse_ics(text))


def _rows(series: Series) -> list[Row]:
    return [
        (_instant(item.start), _instant(item.recurrence_id), item.uid, item.summary, item.cancelled)
        for item in series.instances(include_cancelled=True)
    ]


class RangeEditingMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.series: dict[str, Series] = {}
        self.clock = Clock("floating")
        self.model = RangeModel(self.clock, "s0", [], [])
        self.rule_values: set[datetime] = set()
        self.firsts: dict[str, datetime] = {}

    @initialize(data=st.data())
    def build(self, data: st.DataObject) -> None:
        self.clock = clock = Clock(data.draw(st.sampled_from(KINDS)))
        wall = datetime.combine(data.draw(st.sampled_from(DAYS)), data.draw(st.sampled_from(TIMES)))
        dtstart = clock.instant(wall)
        master = [
            "SUMMARY:Sync",
            _line(clock, "DTSTART", dtstart),
            "DURATION:PT1H",
            f"RRULE:{data.draw(st.sampled_from(RULES))}",
        ]
        plain = _series(_calendar(master))["s0"]
        recurrence = plain.master.recurrence
        assert recurrence is not None
        rule_only = RecurrenceSet(recurrence.rule, provider=recurrence.provider)
        values = [_instant(value) for value in rule_only]
        self.rule_values = set(values)
        excluded = data.draw(st.sets(st.sampled_from(values[1:]), max_size=2))
        added = [
            clock.instant(clock.wall(values[day]) + timedelta(hours=5))
            for day in data.draw(st.sets(st.integers(0, len(values) - 1), max_size=2))
        ]
        master += [_line(clock, "EXDATE", value) for value in sorted(excluded)]
        master += [_line(clock, "RDATE", value) for value in sorted(added)]
        base = [_instant(value) for value in _series(_calendar(master))["s0"].master.starts()]
        chosen = data.draw(st.lists(st.sampled_from(base), max_size=4, unique=True))
        ranges = chosen[: data.draw(st.integers(0, len(chosen)))]
        singles: list[tuple[datetime, datetime, str]] = []
        blocks: list[list[str]] = []
        model_ranges: list[Range] = []
        for index, recurrence_id in enumerate(chosen):
            target = clock.instant(clock.wall(recurrence_id) + data.draw(shifts))
            block = [_line(clock, "DTSTART", target)]
            if recurrence_id in ranges:
                shift = clock.wall(target) - clock.wall(recurrence_id)
                cancelled = data.draw(st.integers(0, 4)) == 0
                summary = f"Range {index}"
                model_ranges.append(Range(recurrence_id, shift, summary, cancelled))
                block += [
                    _line(clock, "RECURRENCE-ID", recurrence_id, ";RANGE=THISANDFUTURE"),
                    f"SUMMARY:{summary}",
                    *(["STATUS:CANCELLED"] if cancelled else []),
                ]
            else:
                singles.append((recurrence_id, target, f"Single {index}"))
                block += [_line(clock, "RECURRENCE-ID", recurrence_id), f"SUMMARY:Single {index}"]
            blocks.append(block)
        order = data.draw(st.permutations(blocks))
        self.series = _series(_calendar(master, *order))
        self.model = RangeModel(clock, "s0", base, model_ranges)
        for recurrence_id, target, summary in singles:
            self.model.singles[recurrence_id] = Change(target, summary, False)
        self.firsts = {"s0": values[0]}

    def _pick(self, index: int) -> tuple[Series, datetime]:
        ids = self.model.ids()
        recurrence_id = ids[index % len(ids)]
        return self.series[self.model.owner[recurrence_id]], recurrence_id

    @precondition(lambda self: bool(self.model.owner))
    @rule(index=picks, shift=shifts, summary=st.sampled_from(("Lab", "Exam")))
    def override(self, index: int, shift: timedelta, summary: str) -> None:
        series, recurrence_id = self._pick(index)
        current = series.instance(recurrence_id)
        assert current is not None
        series.override(recurrence_id, start=current.start + shift, summary=summary)
        before = self.model.current(recurrence_id)
        self.model.singles[recurrence_id] = Change(before.start + shift, summary, before.cancelled)

    @precondition(lambda self: bool(self.model.owner))
    @rule(index=picks)
    def cancel(self, index: int) -> None:
        series, recurrence_id = self._pick(index)
        series.cancel(recurrence_id)
        before = self.model.current(recurrence_id)
        self.model.singles[recurrence_id] = Change(before.start, before.summary, True)

    @precondition(lambda self: bool(self.model.owner))
    @rule(index=picks)
    def restore(self, index: int) -> None:
        series, recurrence_id = self._pick(index)
        series.restore(recurrence_id)
        self.model.singles.pop(recurrence_id, None)

    @precondition(lambda self: 0 < len(self.series) < 3)
    @rule(index=picks)
    def cut(self, index: int) -> None:
        series, at = self._pick(index)
        if at not in self.rule_values or at == self.firsts[series.uid]:
            return
        uid = f"s{len(self.series)}"
        head, tail = split(series, at, uid=uid)
        self.series[series.uid], self.series[uid] = head, tail
        self.firsts[uid] = at
        self.model.split(at, uid)

    @invariant()
    def same_instances_in_the_same_order_as_the_model(self) -> None:
        for uid, series in self.series.items():
            assert _rows(series) == self.model.rows(uid)

    @invariant()
    def short_windows_find_every_moved_instance(self) -> None:
        for uid, series in self.series.items():
            rows = self.model.rows(uid)
            for row in rows:
                low, high = row[0] - timedelta(minutes=30), row[0] + timedelta(minutes=30)
                found = [
                    (_instant(item.start), _instant(item.recurrence_id))
                    for item in series.between(low, high, include_cancelled=True)
                ]
                assert found == [item[:2] for item in rows if low <= item[0] < high]

    @invariant()
    def written_calendar_reads_back_the_same(self) -> None:
        events = [event for series in self.series.values() for event in series.events()]
        again = load_series(parse_ics(format_calendar(events)))
        assert sorted(again) == sorted(self.series)
        for uid, series in again.items():
            assert _rows(series) == self.model.rows(uid)


RangeEditingMachine.TestCase.settings = settings(stateful_step_count=12)
TestRangeEditingMachine = RangeEditingMachine.TestCase
