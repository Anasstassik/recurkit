from datetime import datetime

from recurkit import Rule
from recurkit.calendar_math import Weekday
from recurkit.rule.model import Frequency, WeekdayNum

PLAIN_PARTS: dict[str, object] = {
    "by_month": [3],
    "by_week_no": [10],
    "by_year_day": [60, 61, 62, 63, 64, 65, 66],
    "by_month_day": [1, 2, 3, 4, 5, 6, 7],
    "by_day": [WeekdayNum(Weekday.MO)],
    "by_set_pos": [1],
    "by_hour": [9],
    "by_minute": [30],
    "by_second": [15],
    "wkst": 6,
}


def test_constructor_turns_lists_into_tuples_and_plain_values_into_enums() -> None:
    rule = Rule(Frequency.YEARLY, dtstart=datetime(2026, 1, 1, 9), **PLAIN_PARTS)  # type: ignore[arg-type]
    assert rule.by_month == (3,)
    assert rule.by_week_no == (10,)
    assert rule.by_year_day == (60, 61, 62, 63, 64, 65, 66)
    assert rule.by_month_day == (1, 2, 3, 4, 5, 6, 7)
    assert rule.by_day == (WeekdayNum(Weekday.MO),)
    assert rule.by_set_pos == (1,)
    assert (rule.by_hour, rule.by_minute, rule.by_second) == ((9,), (30,), (15,))
    assert rule.wkst is Weekday.SU
    assert rule.to_text() == (
        "FREQ=YEARLY;BYMONTH=3;BYWEEKNO=10;BYYEARDAY=60,61,62,63,64,65,66;"
        "BYMONTHDAY=1,2,3,4,5,6,7;BYDAY=MO;BYHOUR=9;BYMINUTE=30;BYSECOND=15;BYSETPOS=1;WKST=SU"
    )
    assert rule == Rule.parse(rule.to_text(), dtstart=datetime(2026, 1, 1, 9))
