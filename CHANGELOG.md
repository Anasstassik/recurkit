# Зміни

Формат за [Keep a Changelog](https://keepachangelog.com/uk/1.1.0/), версії за
[Semantic Versioning](https://semver.org/lang/uk/).

## [1.0.0] — 2026-11-30

Фінальна версія. Цифри і відповідь на проміжний фідбек:
[docs/final-report.md](docs/final-report.md).

### Додано

- Погодинні та менші частоти: `FREQ=HOURLY`, `MINUTELY`, `SECONDLY` і частини
  BYHOUR, BYMINUTE, BYSECOND для всіх частот (D-24–D-27). Таблиця «розширює чи
  обмежує» RFC 5545 3.3.10 тепер повна, усі 42 приклади RRULE з RFC проходять.
- Компоненти iCalendar: значення DURATION (D-12), VEVENT з DTEND, DURATION і
  подіями на цілий день, `parse_ics` для календарів з кількома подіями,
  екранування TEXT і запис подій назад.
- RECURRENCE-ID з RANGE: перевизначення і скасування одного екземпляра,
  RANGE=THISANDFUTURE (D-13, D-23).
- Пакет `series`: `Series`, екземпляри, поділ серії на екземплярі для правил з
  UNTIL і з COUNT, `load_series` за UID.
- VTIMEZONE: читання STANDARD і DAYLIGHT, `VTimezoneProvider`, що рахує зміни
  зсуву власним генератором дат; TZID у файлі спершу шукається у VTIMEZONE того
  самого VCALENDAR (D-28–D-30).
- `PosixProvider` у продакшн-коді і запис VTIMEZONE з POSIX-рядка (D-31).
- Командний рядок `recurkit`: `validate` і `expand` для файлів .ics,
  `recurkit --version`.
- Тести: PP1–PP5, P9, P10 (машина станів для редагування серій), матриця
  негативних сценаріїв, CLI як окремий процес, dateutil для sub-daily,
  `zoneinfo` для всіх провайдерів.
- mutmut 3.9 з фіксованим seed Hypothesis і окремий workflow у GitHub Actions.
- Bug lab: `tools/buglab.py` і 20 дефектів у `tests/buglab/defects/`.
- `docs/design.md` і `docs/design-document.pdf` — затверджений дизайн-документ
  зі змінами після фідбеку.

### Змінено

- `Rule` можна створити лише валідним: парсер повертає `RuleParts`, перевірка
  відбувається в конструкторі, `dtstart` обов'язковий (D-20).
- Вид серії (дата, плаваючий, UTC, пояс) визначається один раз, перетворення
  поясу — у `ZoneFrame` (D-21).
- Одна публічна точка входу для віконних запитів у `expand` (D-22), контракт
  import-linter забороняє іншим шарам імпортувати підмодулі `expand`.
- `recurkit.expand` приймає лише правила без TZID; `until=` — горизонт, ранішою
  межею лишається UNTIL правила (D-17).
- Вікна поясних запитів розширюються лише на зміну зсуву біля межі (D-26).
- mypy перевіряє і тести; CI запускає набір двічі: в UTC і з
  `TZ=Europe/Kyiv`; Hypothesis у CI з `derandomize`.

### Виправлено

- Writer не міг записати UTC-серію з RDATE або EXDATE в іншому поясі (баг 1).
- Цифри не з ASCII і переноси рядка приймались у значеннях правила (баг 2).
- `expand` читав UTC UNTIL як місцевий час (баг 3).
- Поясні серії на краях календаря (0001-01-01, 9999-12-31) падали з
  `OverflowError`, а плаваюча `FREQ=WEEKLY;WKST=SU` з 0001-01-01 — з
  `ValueError`. Тепер вони дають значення, а місцевий час поза діапазоном дає
  `TimeZoneError` (баг 4, D-18).
- TZID-значення в плаваючій серії давало `TypeError`; тепер `ICalParseError` з
  номером рядка або `RuleValidationError` RSET-04 (баг 5, D-19).
- `before` перебирав усі періоди від DTSTART (баг 6).
- Погодинні значення в поясі виходили з порядку біля переходів часу.
- Sub-daily правила з рідкісними BYHOUR, BYMINUTE, BYSECOND перебирали мільйони
  порожніх періодів; тепер генератор переходить одразу до наступного дозволеного
  значення.
- `after()` для правил, де BYSETPOS не досягає жоден період, перебирав періоди
  до 9999 року (D-32).

## [0.1.0] — 2026-11-22

Проміжний етап 1: [docs/milestone-1.md](docs/milestone-1.md).

### Додано

- Календарна арифметика: високосні роки, довжини місяців, дні тижня, номери
  тижнів з WKST.
- Модель `Rule`, парсер RRULE з позиціями помилок, валідація з ID вимог,
  опис правила англійською.
- Лінивий генератор дат для DAILY, WEEKLY, MONTHLY і YEARLY з усіма BYxxx,
  BYSETPOS, BYWEEKNO і BYYEARDAY; віконні запити з перестрибуванням періодів.
- `RecurrenceSet`: RRULE + RDATE − EXDATE, часові пояси з правилами для DST gap
  і fold (D-05).
- `TimeZoneProvider`, `ZoneInfoProvider`, `FakeProvider` з POSIX TZ-рядками.
- Розбір і запис рядків DTSTART, RRULE, RDATE і EXDATE.
