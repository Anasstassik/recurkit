from __future__ import annotations

import re

_REQUIREMENT_ID = re.compile(r"^[A-Z]+-\d{2}$")


class RecurKitError(Exception): ...


class RuleSyntaxError(RecurKitError, ValueError):
    def __init__(self, message: str, *, text: str | None = None, position: int | None = None):
        self.message = message
        self.text = text
        self.position = position
        super().__init__(self._format())

    def _format(self) -> str:
        if self.position is None:
            return self.message
        return f"{self.message} (at position {self.position})"


class RuleValidationError(RecurKitError, ValueError):
    def __init__(
        self,
        requirement_id: str,
        message: str,
        *,
        part: str | None = None,
        value: object = None,
    ):
        if not _REQUIREMENT_ID.match(requirement_id):
            raise ValueError(f"malformed requirement id: {requirement_id!r}")
        self.requirement_id = requirement_id
        self.message = message
        self.part = part
        self.value = value
        super().__init__(f"[{requirement_id}] {message}")


class ICalParseError(RecurKitError, ValueError):
    def __init__(self, message: str, *, line: int | None = None):
        self.message = message
        self.line = line
        super().__init__(message if line is None else f"line {line}: {message}")


class QueryError(RecurKitError, ValueError):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class BoundKindError(RecurKitError, TypeError):
    def __init__(
        self, message: str = "query bound and DTSTART must both be naive or both be aware"
    ):
        self.message = message
        super().__init__(message)


class TimeZoneError(RecurKitError):
    def __init__(self, message: str, *, tzid: str | None = None):
        self.message = message
        self.tzid = tzid
        super().__init__(message if tzid is None else f"{message}: {tzid!r}")


class SeriesError(RecurKitError, ValueError):
    def __init__(self, message: str, *, uid: str | None = None):
        self.message = message
        self.uid = uid
        super().__init__(message)
