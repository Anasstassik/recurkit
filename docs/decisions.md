# Design decisions

Places where RecurKit interprets RFC 5545 or differs from the design document.

## D-01. Rule is a pure model

`Rule` only stores and parses a rule (`Rule.parse(text, dtstart, tzid)`).
Generating dates is done by `expand`: `occurrences(rule)`, `between(rule, a, b)`,
`after(rule, x)`, for a rule without TZID (D-17). A method on `Rule` would make `rule` import `expand` and break
the layers `recurrence_set -> expand -> rule`. Method-style calls are on
`RecurrenceSet`.

## D-02. The generator works in local time

`expand` produces naive wall-clock times and knows nothing about time zones.
To skip times inside a DST gap (TZ-03), it takes a function
`is_valid(local) -> bool`. `recurrence_set` passes one that asks the time zone
provider.

## D-03. An unmatched DTSTART is not added (RRULE-12)

The RFC says the result is undefined if DTSTART does not match the rule.
RecurKit never adds DTSTART by force: a matching DTSTART comes out of the
generator as the first date, an unmatched one is skipped, and COUNT counts only
rule dates. dateutil does the same.

## D-04. `calendar_math` is the bottom layer

`Weekday` lives in `calendar_math`, and `rule` and `expand` import it.
`calendar_math` imports nothing from RecurKit.

## D-05. Times in a DST gap (TZ-02, TZ-03)

The RFC contradicts itself: 3.3.10 says rule instances in a gap MUST be ignored,
3.8.5.3 says they are shifted like explicit times. RecurKit does this:

- Rule instance: in a gap it is dropped and not counted in COUNT; in a fold it is the first occurrence.
- DTSTART: in a gap it is shifted (02:30 -> 03:30) and counted; in a fold it is the first occurrence.
- RDATE / EXDATE: in a gap it is shifted; in a fold it is the first occurrence.

BYSETPOS picks its positions from the values of a period before the gap filter
drops a value, so `FREQ=DAILY;BYHOUR=1,2,3;BYMINUTE=30;BYSETPOS=2` gives no
value on the day the clocks go forward from 02:00: position 2 is 02:30, which
does not exist. The positions are a property of the rule; the zone only
decides which of the chosen wall times exist.

EXDATE is compared as a UTC instant, so it can be in any zone. A UTC UNTIL of a
zoned rule is converted to wall-clock time by `recurrence_set`.

## D-06. Differences from dateutil

The differential tests skip these cases. RecurKit follows the RFC.

- `BYDAY=MO,-1FR`: dateutil intersects the two lists; RecurKit gives every Monday and the last Friday.
- DAILY with COUNT across a DST gap: dateutil counts the shifted time; RecurKit drops it and counts the next day (TZ-03).
- `YEARLY;BYMONTH=7;BYDAY=51SA`: dateutil raises IndexError; RecurKit returns no date for that period.
- BYWEEKNO for the last week of the previous year: dateutil is off by one week; RecurKit uses the day's own week-year (RRULE-26).
- BYSETPOS in the first week of a WEEKLY rule when DTSTART is not on WKST: dateutil uses only the days from DTSTART; RecurKit uses the whole week, then drops days before DTSTART (RRULE-22).
- Negative BYWEEKNO for days in week 1 of the next year: dateutil does not check it; RecurKit counts from the end of that week-year.
- A zoned HOURLY, MINUTELY or SECONDLY rule across a DST change: dateutil gives wall times in the gap and counts them; RecurKit drops them (TZ-03). In a fold both give each wall time once, at its first instant. Apart from that the two agree, and a differential test checks it in Europe/Berlin and America/New_York.
- RFC example "Every 3 hours from 9:00 AM to 5:00 PM on a specific day" has `UNTIL=19970902T170000Z`, which is 13:00 EDT, but lists 15:00. RecurKit follows UNTIL, so the RFC example test uses `UNTIL=19970902T210000Z` (17:00 EDT), which gives the listed 09:00, 12:00, 15:00.

## D-07. BYWEEKNO and BYYEARDAY

Optional in the design document, added in milestone 1. A YEARLY rule keeps the
days that pass every given part, in the order BYMONTH, BYWEEKNO, BYYEARDAY,
BYMONTHDAY, BYDAY. BYWEEKNO without BYDAY gives all seven days of the week, as
in dateutil. Defaults from DTSTART are not used when either part is present.

A week can cross New Year: week 53 of 2020 runs from 28 December 2020 to
3 January 2021. Its days belong to the calendar year they fall in, so BYSETPOS
counts 1 and 3 January among the dates of 2021, as dateutil does. For
`FREQ=YEARLY;BYWEEKNO=6,53;BYDAY=FR,SU;BYSETPOS=2` the 2021 value is
3 January 2021, not 14 February 2021. RFC 5545 does not decide this.

## D-08. Content lines are parsed before stage 4

`recurkit.ical` already unfolds content lines and builds a `RecurrenceSet` from
DTSTART, RRULE, RDATE and EXDATE. VCALENDAR, VEVENT, DURATION and the CLI stay
in stage 4.

## D-09. `series` is a package

The design document lists series.py and availability.py as single modules
of about 550 and 600 lines. `series` became the package `recurkit/series/`,
like `rule/` and `expand/`; imports stay as planned:
`from recurkit.series import Series`. Free-time search (`availability`) was
moved to "if time allows" after the midterm review and does not exist.

## D-10. The VTIMEZONE engine uses the rule generator

`ical/vtimezone_provider.py` computes the onsets of STANDARD and DAYLIGHT
observances with `expand`, as the design document asks. It lives in `ical`
because it reads parsed VTIMEZONE components; `expand`, `rule` and
`calendar_math` never import `timezones` or `ical` (import-linter contract).

## D-11. The CLI is not core code

`recurkit/cli.py` and `recurkit/__main__.py` are not counted as core lines:
`pygount --format=summary --names-to-skip="cli.py,__main__.py" recurkit`.
The bug lab runner lives in `tools/`, outside the package.

## D-12. DURATION follows the RFC grammar strictly

`PT1H20S` (hours and seconds without minutes) and `P1W2D` (weeks with days) are
rejected, as the grammar of RFC 5545 3.3.6 allows neither. Days and weeks are
added on the local clock, hours, minutes and seconds as exact time (DUR-02), so
`P1D` across a DST change keeps the wall-clock time and `PT24H` does not.

## D-13. Overrides belong to their master event

`parse_ics` attaches every VEVENT with RECURRENCE-ID to the VEVENT with the
same UID and no RECURRENCE-ID (`Event.overrides`). RECURRENCE-ID is compared
as an instant, so it may be written in UTC or in another zone than the master.
An override whose master is not in the file stays a standalone event, because
the RFC allows sending single instances. Two masters with one UID, or two
overrides of one instance, are an `ICalParseError`. Applying overrides to the
instances of a series is done by `recurkit.series` (stage 5).

## D-14. A series is a master with its instances

`recurkit.series.Series` builds `Instance` values from the master event and
its overrides. An override must keep the value kind of DTSTART (DATE,
floating or zoned DATE-TIME) both in RECURRENCE-ID and in its new start,
otherwise it is a `SeriesError`. An override whose RECURRENCE-ID is not an
instance of the rule is still listed, as RFC 5545 allows adding instances this
way. Instances come in order of their start; cancelled ones are skipped unless
`include_cancelled=True`.

## D-15. Rules without any value are valid

`FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30` passes validation, as RFC 5545 does not
forbid it, but it has no value. Every day-level filter (month, day of the
month, weekday, day of the year, week number for a given WKST) repeats after
400 years of the Gregorian calendar, which hold exactly 146 097 days, 20 871
weeks and 4 800 months. So the periods of a rule repeat after
`units / gcd(units, INTERVAL)` steps (`periods.steps_in_cycle`), and a walk
that has expanded that many periods in a row without a value can stop: the
rule has no further value. A sub-daily walk stops after 146 097 days without a
matching day when it visits every day, or after the common cycle of its step
and the Gregorian calendar (`_cycle_days`, stopping at 146 097 days if no day
in a 400-year cycle matches). The walk of the example above now ends after
about 11 700 periods instead of scanning up to 9999 (2.9 million periods,
about 15 seconds before). `before()` may start such a walk once per window
(D-26), so it costs a few cycles at most. The property
`test_every_public_query_gives_a_value_or_a_recurkit_error_within_a_budget`
(PP8) checks every public query of rules of any frequency, with COUNT, UNTIL
or neither, on values of every kind across years 1 to 9999: each gives a
value or a `RecurKitError`, within a budget that grows with the distance to
the value it returns, and within a fixed budget when there is none.

## D-16. What a value of a zoned set carries

A value of a zoned set is a `datetime` with the fixed UTC offset of its own
instant, named by the TZID. It is an instant, not a zone: adding `timedelta`
to it keeps the offset, so the result can be an hour off the wall clock across
a DST change. Arithmetic on nominal durations (days and weeks) is done by the
library on the local clock: `Duration.add_to_local`, `Event.end_for`
(DUR-02), and the next value of a set always comes from the set.

## D-17. `expand` takes floating rules; `until=` is a horizon

`expand` works on local time only (D-02), so a rule with a TZID cannot go
through it: its UNTIL is a UTC instant (RRULE-10) that only a time zone can
turn into a wall-clock time. `occurrences`, `between`, `after`, `before` and
`is_occurrence` raise `TimeZoneError` for such a rule at the call, before any
value is produced (Bug 3 of the midterm review). A zoned rule is expanded
through `RecurrenceSet`, which converts UNTIL to local time once, when the set
is built, and hands `expand` the same rule without its TZID.

The `until=` argument of these functions is a horizon on top of the rule: the
earlier of `until=` and the rule's own UNTIL wins, so a query never returns a
value that is not in the rule. A naive or UTC `until=` is first brought to the
kind of DTSTART. The contract test in `tests/unit/test_until_horizon.py` checks
all four functions against `RecurrenceSet` with a horizon before, at and after
UNTIL.

## D-18. The range of dates

A floating or all-day series works on every day from 0001-01-01 to
9999-12-31. A week that starts before 0001-01-01 (WKST=SU and DTSTART on
Monday 0001-01-01) is cut at the first day of the calendar, and the weekdays
of a week are counted from its first existing day. A zoned value is supported
while its UTC instant lies in the same years: the provider never looks at a
day outside them, and a local time that has no such instant (0001-01-01 00:30
at UTC+2, or 9999-12-31 23:30 in New York) raises `TimeZoneError`, never
`OverflowError` (Bug 4 of the midterm review). A query bound in UTC near either
end works, up to `datetime.max` in UTC: a bound whose local time would leave the
years stays an instant (`ZoneFrame.bound`) and the local search window is cut at
`datetime.min`/`datetime.max`. A naive bound is a local time and follows the
same rule. `ZoneInfoProvider` answers for an instant within a day of either end
with the offset two days inside, as no zone changes its offset there, so a
zoneinfo series reaches 9999-12-31 east of UTC and 0001-01-01 west of it.
Every shift of a value goes through `calendar_math.shifted`, which reports
leaving the years in one way: `RuleValidationError` [DT-05]. This covers the
end of an event (an all-day instance on 9999-12-31 has no end, as its end would
be 10000-01-01), a DURATION, a THISANDFUTURE shift and a zoned end whose local
time is after 9999. `recurkit expand --to 9999-12-31` lists the last day.
UTC-OFFSET hours stop at 23 (TZC-04), and POSIX TZ strings are checked field by
field when read: offsets up to 24 hours, switch times up to 167 hours, `Mm.n.d`
with 1 <= m <= 12, 1 <= n <= 5, 0 <= d <= 6, `Jn` with 1 <= n <= 365 and `n`
with 0 <= n <= 365.

## D-19. The kind of an RDATE or EXDATE value

A series has one of four kinds: all-day, floating, UTC or zoned. An explicit
value of a UTC series may be written in UTC or with any TZID; it is stored in
UTC (Bug 1 of the midterm review). A floating series accepts only floating
values: a UTC value or a value with a TZID has no meaning on a clock that is
not tied to a zone, so `parse_recurrence` and `parse_ics` raise
`ICalParseError` with the line number, and `RecurrenceSet` raises
`RuleValidationError` (RSET-04), never a bare `TypeError`.

`TimeZoneError` stays a `RecurKitError` that is not a `ValueError`: an unknown
or unusable zone is a problem of the zone data, not of the value the caller
passed, and the parsers catch `ValueError` to turn bad values into syntax
errors, which must not swallow zone errors.

## D-20. A `Rule` is valid by construction

`parse_rrule` returns `RuleParts`: the parts as written, with an optional
DTSTART, which may break any RRULE check. `Rule` is a `RuleParts` whose
constructor runs every check and needs DTSTART (RULE-01), so a rule built
directly, by `dataclasses.replace` or by `validate` is always valid, and the
expansion and `RecurrenceSet` never see an invalid rule (cluster A of the
midterm review). Tests of the validator build `RuleParts`.

## D-21. A set decides its kind once and keeps its zone in a `ZoneFrame`

`RecurrenceSet` works out its `ValueKind` (all-day, floating, UTC or zoned)
from DTSTART and the TZID when it is built, and every check of an RDATE,
EXDATE or query bound asks that kind (`ValueKind.accepts`) instead of looking
at `date`, `datetime` and `tzinfo` again (cluster B of the midterm review). A
zoned set holds one frozen `ZoneFrame(provider, tzid)`, which checks the zone
once and does every conversion: `place` (a wall time or an instant to a value
in the zone), `to_local`, `exists` and `local_window`. A set without a zone has
no frame, so there is no provider without a TZID or TZID without a provider.
`local_window` widens a window of instants by `ZoneFrame.margin`, the change of
UTC offset within `OFFSET_PROBE` (one day) of the bound (D-26), because in a
DST fold a wall time later than the bound's wall time can be an earlier
instant; a unit test of the frame fails without the margin.

## D-22. Each check of the expansion happens in one place

The expansion builds its limit filters and its week numbering once per rule
or year and passes them on: `expand_period`, `period_occurrences` and
`week_no_matches` take them as required arguments, with no fallback that
computes them again (cluster C of the midterm review). A numbered weekday in a
plan is an `NthWeekday` whose number is an `int`, so no expander checks for a
missing number. Code outside `recurkit.expand` imports only the package:
`candidates(rule, start=None, ...)` is the one entry point that walks from
DTSTART or jumps to `start`, and an import-linter contract forbids importing
the submodules of `expand` from `recurrence_set`, `ical`, `series` and `cli`.

## D-23. THISANDFUTURE overrides are applied, not split

A VEVENT with `RECURRENCE-ID;RANGE=THISANDFUTURE` keeps the UID of its
series, so `Series` applies it in place instead of calling `split`, which
needs a new UID. The override moves its instance and every later one by the
shift between its DTSTART and its RECURRENCE-ID, measured in the wall time of
the series zone, so a 10:00 → 11:30 change stays at 11:30 after a DST change
(SER-08). Length, SUMMARY, STATUS and TRANSP come from the override, so a
cancelled THISANDFUTURE override ends the series. The latest such override at
or before an instance applies, and a single override of that instance wins
over it. A window query widens its search in wall time by the largest shift
and then filters by instant (D-23 used to widen the instants, which missed an
instance moved into the window across the end of summer time), so an instance
moved into the window from outside is found. A THISANDFUTURE override whose
RECURRENCE-ID is not an instance adds no instance and moves nothing: unlike a
single override (D-14), it only changes instances that exist. Instances come in order of their
start, as D-14 says, also when a shift moves one past the next: the listing
reads ahead by the largest shift (plus a day for a change of UTC offset) and
stays lazy. `load_series(calendar)` builds one
`Series` per master by UID; an override without its master stays a standalone
event, as in D-13. `recurkit expand` lists the instances of each series, with
moved, cancelled and THISANDFUTURE overrides applied.

## D-24. Times of day before sub-daily frequencies

BYHOUR, BYMINUTE and BYSECOND come first for the frequencies RecurKit already
expands. A plan keeps the times of day of the rule (`Rule.times_of_day`):
every combination of the given hours, minutes and seconds, with a missing part
taken from DTSTART, in the zone of DTSTART. Each day of a period gives one
value per time of day, and BYSETPOS then counts values, not days, as RFC 5545
and dateutil do (RRULE-29). Values before DTSTART on its own day are skipped
like any value before DTSTART. A second of 60 is rejected (RRULE-27), as in
DATE-TIME values.

## D-25. Sub-daily periods are counted in wall-clock time

HOURLY, MINUTELY and SECONDLY rules have their own generator
(`expand/subdaily.py`), because their periods are shorter than the days the
other expanders work with. A period starts at DTSTART cut to the start of its
hour, minute or second plus a multiple of INTERVAL units, so window queries
jump straight to the period of a bound. A period whose day fails BYMONTH,
BYYEARDAY, BYMONTHDAY or BYDAY is skipped together with the rest of that day.
BYHOUR, BYMINUTE (MINUTELY and SECONDLY) and BYSECOND (SECONDLY) are not
checked period by period. The times of day of the periods repeat with a cycle
of `86400 / gcd(step, 86400)` seconds (the same with minutes and hours), so
the plan computes once, with a modular inverse, which period indexes in the
cycle hit an allowed time, and jumps straight to the next one. A rule whose
INTERVAL never reaches an allowed time (`FREQ=SECONDLY;INTERVAL=2;BYSECOND=1`
from an even second), or whose BYSETPOS is beyond the number of values in a
period (`FREQ=SECONDLY;BYSECOND=0;BYSETPOS=2`), has no values and costs no work at all.
A rule that matches one day a week costs about one period per day, and
`FREQ=SECONDLY;BYSECOND=0` costs one period per value, not sixty. `time_cycle` is cached (`lru_cache`) because every query of a rule builds
its plan again, and the cycle depends only on the unit, the offset of DTSTART
in the day, the step and the allowed times.
Like the other frequencies, a zoned rule is expanded in local wall-clock time,
as dateutil does: across a DST change an HOURLY series keeps its wall times,
and the gap and fold rules of D-05 place each value.

## D-26. Query windows are sized by the zone and by the rule

A zoned window query widens its local window only by the offset change near
each bound: at the low end by how much the offset falls within the next day,
at the high end by how much it fell within the day before. In a DST fold a
wall time later than the bound's wall time can be an earlier instant, so the
window keeps it, but a window far from any transition is not widened at all.
This replaces the fixed day of D-21, which cost a sub-daily set one day of
periods per query (86,400 for SECONDLY). `before` starts its growing windows at
8 periods of the rule (`first_span`) for HOURLY, MINUTELY and SECONDLY, and at
8 days for the other frequencies, as in D-17. Window queries of sub-daily rules
are checked against a walk (P7, PP1 across the DST changes of the fake zones),
and their cost far from DTSTART is pinned by counting expanded periods.

## D-27. A shifted DTSTART and a UTC UNTIL in a sub-daily zoned series

A DTSTART in a DST gap is shifted forward (D-05), and for an HOURLY, MINUTELY
or SECONDLY rule, or a rule with BYHOUR, the shifted time can reach rule
instances that come after DTSTART in wall-clock time: `FREQ=MINUTELY;INTERVAL=15`
from 02:30 in Berlin on 29.03.2026 made 03:30, 03:00, 03:15, 03:30. Rule
instances whose wall time is not after the shifted DTSTART are now dropped and
not counted, like instances in the gap (TZ-03), so the values strictly increase
and COUNT gives exactly COUNT values: 03:30, 03:45, 04:00, 04:15. This holds whether
or not DTSTART matches the rule, because no instance comes before the instant
of DTSTART: `FREQ=HOURLY;BYMINUTE=0` from 02:01 in New York on 08.03.2026 starts
at 04:00, as 03:00 EDT is earlier than 02:01 EST. dateutil works in wall time
and gives 03:00; the differential test follows this decision
(`test_tz_03_zoned_sub_daily_rules_match_dateutil`).

A UTC UNTIL that falls in the second pass of a DST fold used to become the wall
time of that pass, which cut off the later wall times of the first pass even
though their instants are before UNTIL. The local UNTIL is now widened like the
high end of a query window (D-26), and values whose instant is after UNTIL end
the series.

A DTSTART shifted out of a gap that matches the rule (D-03) is kept as an
explicit value of the set next to the RDATEs (`RecurrenceSet._explicit`), but it
is not written as an RDATE. A window query starts its walk over the rule at
the period of its bound, which can skip the period of DTSTART, so it finds the
shifted DTSTART the same way as an RDATE; a walk from DTSTART gives it twice,
and the merge of rule values and explicit values keeps one. `between`, `after`
and `before` around the gap agree with iteration (PP10,
`test_pp10_window_queries_find_a_dtstart_moved_out_of_a_gap`).

## D-28. Reading VTIMEZONE

`parse_ics` reads every VTIMEZONE of a calendar into `Calendar.timezones`
(`recurkit/ical/vtimezone.py`). An observance keeps its DTSTART, both offsets,
TZNAME, RDATEs and its RRULE as an ordinary `Rule` with a floating DTSTART. The
RFC writes UNTIL of such a rule in UTC, which RRULE-09 does not allow for a
floating DTSTART, so the reader moves it to the local time before the change:
`UNTIL=20061029T060000Z` with `TZOFFSETFROM:-0400` becomes 02:00, the onset of
that day (TZC-05). Then the rule passes the usual validation and the expand
layer generates onsets without knowing about time zones. A broken observance
raises `RuleValidationError` with a TZC id and a note naming the VTIMEZONE.
Offsets at an instant come from `VTimezoneProvider` (D-29), and which zone a
TZID means is decided in D-30.

## D-29. Offsets from VTIMEZONE observances

`VTimezoneProvider` (`recurkit/ical/vtimezone_provider.py`) is a
`TimeZoneProvider`, so gaps, folds and `ZoneFrame` work as with zoneinfo. Each
observance gives onsets: its DTSTART, the values of its RRULE (expanded by the
ordinary expand layer, D-28) and its RDATEs. An onset is a local time in
TZOFFSETFROM, so its instant is the onset minus TZOFFSETFROM, and from that
instant TZOFFSETTO is in effect. Before the first onset the zone has the
TZOFFSETFROM of the earliest observance. For an instant each observance is
asked for its last onset at or before it: `expand.before` on its RRULE, which
jumps arithmetically to the period of the instant, and `bisect` on its RDATEs.
The latest of these onsets gives the offset. No list of transitions is kept,
so the work of one query does not grow with the distance from DTSTART, a query
in year 9999 works, and a dense observance rule (`FREQ=MINUTELY` or
`FREQ=SECONDLY`) costs a few periods instead of every minute since its DTSTART
(Bugs 20 and 21 of the final review; `test_offsets_asked_year_after_year_cost_work_linear_in_the_years`).
`count_expanded_periods(limit=...)` raises `WorkLimitExceeded` inside the call
once the limit is passed, so a budget test stops a call that would not end, and
each thread or task has its own counters (`contextvars`). P9 compares offsets, gaps and folds with zoneinfo for Kyiv,
New York, Sydney, Kolkata and Lord Howe (half-hour DST) in 2008-2037, and the
shared transition cases run on all three providers.

## D-30. Which zone a TZID means

`parse_ics` resolves a TZID with the VTIMEZONE of the same VCALENDAR when there
is one, and only otherwise with the provider it was given (zoneinfo by
default). The file's own definition wins even over a zoneinfo zone of the same
name, because RFC 5545 3.6.5 makes the VTIMEZONE the meaning of the TZID inside
that iCalendar object, and an older file may describe rules that zoneinfo has
since changed. Each VCALENDAR of a stream uses only its own VTIMEZONEs. A TZID
that neither knows is still a `TimeZoneError` (TZ-04). The resolver is a
`VTimezoneProvider` with the given provider as its fallback, so events,
series and the CLI need no change: `recurkit expand` now reads a file with a
TZID that zoneinfo does not know (e2e case `own_zone`).

## D-31. POSIX strings and written VTIMEZONEs

A POSIX TZ string, the last line of every TZif file, is enough to describe the
current rules of a zone, so `PosixProvider` turns a mapping of TZIDs to such
strings into a provider without zoneinfo. The parser already lived in
`timezones/posix.py` for tests; it now counts as library code.
`vtimezone_from_posix` writes the same rules as a VTIMEZONE that starts in
1970: one STANDARD observance for a zone without daylight time, otherwise a
DAYLIGHT and a STANDARD observance with a yearly RRULE. `Mm.w.d` becomes
`BYMONTH` with `BYDAY` (week 5 is `-1`), `Jn` becomes `BYMONTH` with
`BYMONTHDAY`, because it never counts February 29, and a zero-based `n`
becomes `BYYEARDAY=n+1`. A switch time outside 00:00-24:00, allowed by POSIX
but not expressible as a DTSTART time, is a `TimeZoneError`.
`format_calendar` now writes the VTIMEZONEs of a parsed calendar before its
events, and an observance UNTIL is written back in UTC (TZC-05), so parsing
the written text gives the same observances. The differential test checks
that a VTIMEZONE written from the five POSIX strings and read back gives the
offsets of `PosixProvider`, and that both equal zoneinfo in 2008-2037.

## D-32. BYSETPOS that no period can reach

A BYSETPOS position is applied to the values of one period, so a position
larger than the most values a period can hold never matches. Before this
change such a rule (for example `FREQ=DAILY;BYHOUR=9;BYSETPOS=2`, or
`FREQ=WEEKLY;BYDAY=MO;BYSETPOS=2`) was empty but still expanded every period
up to year 9999 when `after` or iteration looked for its next value, about
14 seconds per query. `ExpansionPlan.set_pos_reachable` bounds the values of
a period by the days of the frequency (1, 7, 31, 366), by the plain weekdays
(1, 1, 5 or 53 times each), by BYMONTHDAY (1 or 12 times each) and by
BYYEARDAY, times the times of day. When no position fits, the day generator
and the jumping generator stop at once, as the sub-daily generator already
did (D-25). The bound is never smaller than the real count, so a rule that
has values is not affected; a property test checks that every rule judged
unreachable has no value in its first 60 periods. The defect was found by the
window-query properties prepared for the next commit.

The bound now also covers numbered weekdays: each `nTH` weekday adds at most
one day to a month, and one day to a year, or one per month of BYMONTH when
BYMONTH is given (RFC 5545 3.3.10 counts `1MO` inside the month then). So
`FREQ=MONTHLY;BYDAY=1MO;BYSETPOS=2` is empty at once instead of walking about
95 000 periods. A YEARLY rule with BYWEEKNO and a numbered weekday keeps only
the length of the year as its bound. The bound comes from one method,
`ExpansionPlan.values_per_period` (`_values_per_period` for sub-daily plans),
and the code that expands a period checks with an `assert` that the period
never holds more values than that bound. A bound that is too small therefore
fails every test that expands such a period, instead of silently dropping
values; a bound that is too large only costs time. The property
`test_rrule_22_set_pos_picks_the_kth_value_of_every_period` (PP12) checks
BYSETPOS up to one more than the most values a period can hold against a
plain day-by-day predicate.

## D-33. A range override next to a single change of the same instance

`Series` keeps single overrides and THISANDFUTURE overrides apart, so one
instance can carry both: for example the instance of 26.03 that starts the
range "11:30, Sync v2" is later cancelled. The file allows one VEVENT per
RECURRENCE-ID (D-13), so `Series.events()` writes the single override at that
RECURRENCE-ID and moves the range override to the first later instance that
has no single override of its own, with the same wall-clock shift and fields.
The instances read back are the same. If every instance before the next range
override has its own single override, the range changes nothing and is not
written. In memory `Series` still keeps it, so `restore` of one of those
instances before writing gives the values of the range; after writing and
reading back it gives the values of the master.

`split` cuts a range override that started before the cut point: the new
series gets a range override at the cut point with the same shift and
fields, so both parts keep every instance as it was (SER-06, SER-08). It
splits the overrides as `Series` holds them (`Series.changes()`), not as they
are written, so a range hidden under single changes is neither lost nor given
twice to the new series. The model-based test
`tests/stateful/test_series_range_machine.py` (PP6) checks every rule here
together with D-23. Tests:
`test_ser_06_split_after_a_thisandfuture_override_keeps_the_moved_instances`,
`test_ser_08_cancelling_the_first_moved_instance_can_be_written_back`,
`test_range_under_overridden_instances_is_written_from_the_first_free_one`,
`test_ser_06_split_keeps_a_range_hidden_under_a_single_change`,
`test_instances_come_in_start_order_when_a_range_moves_one_past_another`.

## D-34. One table of TEXT properties

`recurkit.ical.contentline.TEXT_PROPERTIES` lists the properties of value type
TEXT that RecurKit reads and writes: SUMMARY, UID, TZNAME, PRODID and the TZID
of a VTIMEZONE. The parser reads each of them through `ContentLine.text()`,
which unescapes `\\`, `\;`, `\,` and `\n` and puts the line number on every
error; the writer writes each through `format_text_line`, which escapes them.
Both refuse a name that is not in the table, so a TEXT value cannot be read
raw on one side and escaped on the other (ICAL-03). A line break (CR LF, LF
or a lone CR) is written as `\n`; any other control character except HTAB is
an error on both sides (ICAL-10). A TZID is also written as a parameter of
DTSTART, RDATE, EXDATE and RECURRENCE-ID, where RFC 5545 3.2.19 allows only
paramtext, so a TZID with a control character, `"`, `;`, `:` or `,` is
rejected when it is read (in VTIMEZONE or in a parameter) and when it is
written. Tests: `test_ical_03_uid_summary_and_prodid_read_back_as_written`,
`test_tzc_06_tzname_is_text_and_reads_back_unchanged`,
`test_ical_10_errors_in_text_values_carry_their_line`.

## D-35. Writing a stream and the zones of a file

`parse_ics` keeps one `Calendar` per VCALENDAR of a stream in
`Calendar.parts` (empty for a single VCALENDAR), next to the flat `events`,
`prodids` and `timezones`. `format_calendar` writes every part as its own
VCALENDAR with its own PRODID and VTIMEZONEs, so two calendars that define
the same TZID differently read back as they were (ICAL-07, D-30). An override
whose master stands in another VCALENDAR is written next to its master.
`format_calendar` given events instead of a `Calendar` also writes the
VTIMEZONE of every TZID that an event took from its file (through
`VTimezoneProvider.timezone`), so `format_calendar(series.events())` of a
series in such a zone reads back (TZC-06, RFC 5545 3.6.5). Two different
VTIMEZONEs with one TZID cannot share a VCALENDAR, so writing such events
together is a `RuleValidationError` [TZC-01]. Tests:
`test_ical_07_a_stream_of_two_calendars_reads_back_with_the_zone_of_each`,
`test_tzc_06_events_are_written_with_the_vtimezones_they_use`,
`test_a_series_in_a_zone_of_its_file_is_written_back_with_that_zone`.

## D-36. Which errors leave a public operation

Every error that comes from the data or from a query is a `RecurKitError`,
as the README promises. A window that ends before it starts is a
`QueryError`, which is also a `ValueError`; a bound of another kind than
DTSTART is a `BoundKindError`, which is also a `TypeError`, so code that
caught the plain types keeps working. A value type built through the API
checks itself: `Duration` (DUR-01), a DATE moved by a time part (EVT-06),
`format_utc_offset` (TZC-04), a parameter value with `"` (ICAL-02) and
`require_dtstart` on `RuleParts` without DTSTART (RULE-01) raise
`RuleValidationError`. The checks stand at the entry points, not in a catch-all
around them: an argument of the wrong Python type (`Rule.parse(42, ...)`)
stays a plain `TypeError`, and an `OverflowError` or `TypeError` from inside
RecurKit is a bug that must stay visible. The CLI turns a file that is not
UTF-8 (RFC 5545 3.1.4) into an error message with the file name, and its
default DTSTART with `--tz` is a local time, so a UTC UNTIL is accepted
(RRULE-10). Tests: `test_a_reversed_window_is_a_query_error_everywhere`,
`test_bad_values_built_through_the_api_are_validation_errors`,
`test_expand_reports_a_file_that_is_not_utf_8`.

## D-37. Where `before()` starts and what the work counter sees

`before()` widens windows backwards from its bound (D-26). Before this change
the bound was taken as given, so a rule that ends long before it (for example
`FREQ=DAILY;UNTIL=20260614T090000` from 1900 and `before(3000-01-01)`) widened
until a window reached UNTIL and then walked every period of that window,
46 186 periods for one call. Now the search starts at the latest value the
query can have: UNTIL (RRULE-11) for a rule, and for a `RecurrenceSet` the
later of UNTIL and the last explicit value at or before the bound. Each window
is first asked only for its first value; for a sub-daily rule the window that
holds a value is then halved until it is no wider than eight steps, so
`FREQ=SECONDLY;BYMONTH=1` with `before(1 July)` no longer walks every second
of January. The sub-daily walk also jumps from a day outside BYMONTH to the
first day of the next allowed month, as the day-level walk already did.
`next_productive_step` now reports every period it skips to
`count_expanded_periods`; a period it keeps is counted once, when it is
expanded. A MONTHLY rule whose INTERVAL never lands on a month of BYMONTH
(the months it visits are those congruent to the DTSTART month modulo
gcd(INTERVAL, 12)) is empty and stops at once, as a BYSETPOS that no period
can reach does (D-32). Tests in `tests/perf/test_laziness.py` give absolute
budgets for these queries and check that the work of `before()` grows only a
little when the distance from the last value to the bound doubles.

## D-38. The grammar is ASCII, numbers have any length

RFC 5234 2.3 says that ABNF strings are case insensitive and US-ASCII, and
RFC 5545 builds every value that is not TEXT from ASCII characters. Before
this change the parsers called `str.upper()` and `str.strip()` first, and
both reach outside ASCII: `upper()` turns `ı` (U+0131) into `I` and `ſ`
(U+017F) into `S`, so `FREQ=DAıLY`, `BYDAY=ſU`, `PT5ſ` and `STATUS:CONFıRMED`
were accepted, and `strip()` removed Unicode spaces and line breaks after
UNTIL, DURATION, STATUS, TZOFFSETTO and inside RDATE lists. Now
`calendar_math.ascii_upper` changes the case only of ASCII text, so a value
with any other character fails the same check as any other malformed value
and keeps its usual error. Values are trimmed of ASCII spaces only; the whole
rule text may still start or end with ASCII white space. TEXT values
(SUMMARY, UID, TZID, TZNAME, PRODID) stay UTF-8 (D-34).

COUNT and INTERVAL are `1*DIGIT` in RFC 5545 3.3.10, and RRULE-05 and
RRULE-06 ask only for a positive value, so the parser now reads any number of
digits (dateutil and libical do the same), and every rule that `Rule` accepts
reads back from `to_text()` (PP4). A sub-daily INTERVAL longer than the
calendar is bounded by the number of steps in years 1 to 9999 before it is
multiplied into a `timedelta`, which gives the same values: only DTSTART.

A time part out of range names its field: hour over 23, minute over 59, or
second over 59. Only second 60 is reported as an unsupported leap second
(RRULE-27).

## D-39. Errors in a file name the line they come from

An error raised while one content line of a file is read names that line, so
a person can find it in an editor. `ICalParseError` carries the line itself;
every other `RecurKitError` raised while a line is read (an unknown TZID in
RDATE, EXDATE, DTEND or RECURRENCE-ID, a DTEND of another value type, an
invalid RRULE of an event or of a VTIMEZONE observance) gets the note
`in RDATE on line 8` before the note of its component, through
`ContentLine.located()`. `parse_ics` and `parse_recurrence` refuse text that is
not a `str` with a plain `TypeError`, like `Rule.parse` (D-36). `Event.end_for`
accepts only a start of the kind of DTSTART (`ValueKind.accepts`) and raises
`BoundKindError` otherwise; it used to return a naive end for a naive start of
a UTC event. Tests: `test_tz_04_an_unknown_tzid_in_any_value_names_its_line`,
`test_an_invalid_rule_of_an_observance_names_the_requirement_and_its_line`,
`test_the_end_of_a_start_of_another_kind_is_a_bound_kind_error`.

## D-40. Conventions the early final feedback asked to write down

- **Windows.** `RecurrenceSet.between` and `expand.between` include both ends
  and take `inclusive=False` to exclude them; `after` and `before` exclude
  their bound unless `inclusive=True`. `Series.between` and
  `Event.starts_between` are half-open, `[low, high)`, because they list
  instances for a calendar view where the next day starts where the last one
  ends; `recurkit expand --to D` is the half-open window up to the day after
  D, and `--to 9999-12-31` reaches the last moment of the calendar (D-18).
- **Order of `recurkit expand`.** Rows are listed in the order of their
  instants, so in a DST fold 01:30 EDT (05:30 UTC) comes before 01:10 EST
  (06:10 UTC). A floating or all-day row is placed as if it were in `--tz`.
- **Cancelled master.** STATUS belongs to the component it is written in
  (RFC 5545 3.8.1.11), and an override is a component of its own (3.8.4.4).
  A cancelled master cancels the instances of its rule and RDATEs, but an
  override that is not cancelled is still listed by `recurkit expand`.
- **Split points.** `split` cuts the rule, so it needs an instance of the rule;
  an RDATE value is an instance of the series (`Series.is_instance`) that can
  be cancelled or moved, but it is not a split point, and splitting there is a
  `SeriesError`.
- **TZID without VTIMEZONE.** RFC 5545 3.6.5 asks for a VTIMEZONE for each
  TZID. `format_calendar` writes the VTIMEZONEs of a parsed file and those
  an event took from its file (D-35); a TZID that came from the provider
  (an IANA name such as `Europe/Kyiv`) is written without one, as most
  producers do, and reads back through zoneinfo (D-30).
- **Whole seconds.** A DATE-TIME has no fraction of a second (3.3.5), so a
  DTSTART, UNTIL, RDATE or EXDATE with microseconds is a `RuleValidationError`
  [DT-06]; before this, `FREQ=DAILY;COUNT=2` from 09:00:00.5 gave the second
  and third day, because the truncated first value counted as earlier than
  DTSTART. `describe()` names the seconds of DTSTART when they are not zero.
- **Event invariants.** `Event` sorts its RDATEs when it is built, so `starts()`
  and `Series.between` do not depend on the order a caller passed them, and a
  THISANDFUTURE flag without a RECURRENCE-ID is a `RuleValidationError`
  [RID-02].

Tests: `test_dt_06_a_value_with_a_fraction_of_a_second_is_rejected`,
`test_describe_names_the_seconds_of_dtstart_when_there_are_any`,
`test_an_event_keeps_its_rdates_in_order`,
`test_expand_lists_rows_in_the_order_of_their_instants_across_a_dst_fold`,
`test_expand_keeps_an_override_that_is_not_cancelled_in_a_cancelled_series`.

## D-41. Types and boundaries from the code review

- **Day frequencies.** The day-level plan works with `DayFrequency`, a
  `Literal` of YEARLY, MONTHLY, WEEKLY and DAILY. Every `match` over it names
  DAILY instead of a default branch, so mypy reports a function that forgets a
  frequency, and `day_frequency` refuses a sub-daily one.
- **Helpers of `RecurrenceSet`.** `recurkit.expand` exports only the
  operations a user calls. The helpers that `RecurrenceSet` needs
  (`candidates`, `first_span`, `last_in_windows`, ...) live in
  `recurkit.expand.internal`, and a fifth import-linter contract keeps `ical`,
  `series` and the CLI out of it. `FakeProvider` is a test aid and is exported
  only from `recurkit.timezones`.
- **Values that keep their invariants.** A `RecurrenceSet` cannot be changed
  after it is built (its RDATEs stay sorted), `Series.master` is read-only, a
  `PosixZone` with daylight time needs both switch rules, `ResolvedTime`
  names the asked wall time `requested` (and the resolved one `wall`), week
  numbers come as `WeekOfYear(year, week, weeks_in_year)`, and both fake and
  VTIMEZONE providers list changes as `Transition(at, offset)`.
- **Errors carry their facts.** A value out of range raises
  `RuleValidationError` with `part` and `value` (RRULE-05, RRULE-06,
  RRULE-27), and the message is built from them. `WeekdayNum`, `Observance`,
  `VTimezone` and `Event` also validate their invariants at construction with
  `RuleValidationError` or `TimeZoneError`. `parse_date_or_datetime`
  raises `RuleSyntaxError`, so its callers catch a library error, not every
  `ValueError`, and the CLI reports a bad `--dtstart` in the same form as a bad
  UNTIL, with the note `in --dtstart`.
- **What a provider accepts.** `utc_offset` answers for every UTC instant in
  years 1 to 9999; `to_local` and `localize` raise `TimeZoneError` when the
  local time would leave those years (D-18). The offset before the first data
  of a zone is the provider's choice: zoneinfo's history, the current POSIX
  rule, or the first TZOFFSETFROM of a VTIMEZONE. The VTIMEZONE provider now
  clamps its lookup two days inside the calendar at both ends; it failed near
  year 1 west of UTC. `test_provider_contract.py` checks the four providers.
- **Names.** One day of offset probing is `OFFSET_PROBE` in both
  `timezones/provider.py` and `ZoneFrame`; the largest shift of a THISANDFUTURE
  override is `Series._max_wall_shift`. `tools/check_doc_names.py` and
  `test_every_code_name_and_path_in_the_documents_exists` fail when a document
  names code that no longer exists.
