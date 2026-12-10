from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from recurkit.errors import ICalParseError, RecurKitError

_NAME = re.compile(r"[A-Za-z0-9-]+")
_SAFE_CHAR = re.compile(r'[^";:,\x00-\x08\x0a-\x1f\x7f]*')
_QSAFE_CHAR = re.compile(r'[^"\x00-\x08\x0a-\x1f\x7f]*')
CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f]")
NOT_PARAMTEXT = re.compile(r'[";:,\x00-\x08\x0a-\x1f\x7f]')
TEXT_PROPERTIES = frozenset({"PRODID", "SUMMARY", "TZID", "TZNAME", "UID"})


@dataclass(frozen=True)
class ContentLine:
    name: str
    value: str
    params: dict[str, tuple[str, ...]] = field(default_factory=dict)
    line: int = 0

    def param(self, name: str) -> str | None:
        values = self.params.get(name.upper())
        if values is None:
            return None
        if len(values) != 1:
            raise ICalParseError(f"parameter {name} must have one value", line=self.line)
        return values[0]

    def text(self) -> str:
        if self.name not in TEXT_PROPERTIES:
            raise ValueError(f"{self.name} is not a TEXT property")
        return unescape_text(self.value, self.line)

    @contextmanager
    def located(self) -> Iterator[None]:
        try:
            yield
        except RecurKitError as exc:
            if not isinstance(exc, ICalParseError) or exc.line is None:
                exc.add_note(f"in {self.name} on line {self.line}")
            raise

    def zone_id(self) -> str | None:
        value = self.param("TZID")
        if value is not None:
            check_zone_id(value, self.line)
        return value


def unfold(text: str) -> Iterator[tuple[int, str]]:
    if not isinstance(text, str):
        raise TypeError("iCalendar text must be a string")
    current: list[str] = []
    start = 0
    for number, raw in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
        if raw[:1] in (" ", "\t"):
            if not current:
                raise ICalParseError("continuation line without a line to continue", line=number)
            current.append(raw[1:])
            continue
        if current:
            yield start, "".join(current)
        current, start = ([raw], number) if raw else ([], number)
    if current:
        yield start, "".join(current)


class _LineReader:
    def __init__(self, text: str, line: int):
        self.text = text
        self.pos = 0
        self.line = line

    def error(self, message: str) -> ICalParseError:
        return ICalParseError(f"{message} (column {self.pos + 1})", line=self.line)

    def take(self, pattern: re.Pattern[str]) -> str:
        match = pattern.match(self.text, self.pos)
        assert match is not None
        self.pos = match.end()
        return match.group()

    def name(self) -> str:
        match = _NAME.match(self.text, self.pos)
        if match is None:
            raise self.error("expected a name")
        self.pos = match.end()
        return match.group().upper()

    def expect(self, char: str) -> None:
        if not self.text.startswith(char, self.pos):
            raise self.error(f"expected {char!r}")
        self.pos += 1

    def peek(self) -> str:
        return self.text[self.pos : self.pos + 1]

    def param_value(self) -> str:
        if self.peek() == '"':
            self.pos += 1
            value = self.take(_QSAFE_CHAR)
            self.expect('"')
            return value
        return self.take(_SAFE_CHAR)


def parse_content_line(text: str, line: int = 0) -> ContentLine:
    reader = _LineReader(text, line)
    name = reader.name()
    params: dict[str, tuple[str, ...]] = {}
    while reader.peek() == ";":
        reader.pos += 1
        param = reader.name()
        reader.expect("=")
        values = [reader.param_value()]
        while reader.peek() == ",":
            reader.pos += 1
            values.append(reader.param_value())
        if param in params:
            raise reader.error(f"parameter {param} is repeated")
        params[param] = tuple(values)
    reader.expect(":")
    return ContentLine(name, text[reader.pos :], params, line)


def parse_content_lines(text: str) -> list[ContentLine]:
    return [parse_content_line(logical, number) for number, logical in unfold(text)]


def check_zone_id(value: str, line: int | None = None) -> None:
    found = NOT_PARAMTEXT.search(value)
    if found is not None:
        raise ICalParseError(f"TZID {value!r} cannot contain {found.group()!r}", line=line)


def unescape_text(value: str, line: int | None = None) -> str:
    result: list[str] = []
    chars = iter(value)
    for char in chars:
        if CONTROL.match(char):
            raise ICalParseError(f"control character {char!r} in TEXT value", line=line)
        if char != "\\":
            result.append(char)
            continue
        escaped = next(chars, "")
        if escaped in ("n", "N"):
            result.append("\n")
        elif escaped in ("\\", ";", ","):
            result.append(escaped)
        else:
            raise ICalParseError(f"invalid escape sequence \\{escaped} in TEXT value", line=line)
    return "".join(result)


def split_values(value: str) -> list[str]:
    return [item.strip(" ") for item in value.split(",") if item.strip(" ")]
