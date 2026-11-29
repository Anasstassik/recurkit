from collections.abc import Iterable
from datetime import date, datetime


def moment(value: date | None) -> datetime:
    assert isinstance(value, datetime)
    return value


def moments(values: Iterable[date]) -> list[datetime]:
    return [moment(value) for value in values]


def walls(values: Iterable[date]) -> list[datetime]:
    return [moment(value).replace(tzinfo=None) for value in values]
