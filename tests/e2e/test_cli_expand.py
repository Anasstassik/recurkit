import io
from pathlib import Path

import pytest

from recurkit.cli import main

TEAM = str(Path(__file__).resolve().parents[1] / "data" / "ics" / "team.ics")


def _run(*args: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(list(args), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def test_expand_lists_the_design_document_dates_in_kyiv() -> None:
    code, out, err = _run(
        "expand", TEAM, "--from", "2026-01-01", "--to", "2026-06-30", "--tz", "Europe/Kyiv"
    )
    assert (code, err) == (0, "")
    planning = [line[:10] for line in out.splitlines() if line.endswith("Monthly planning")]
    assert planning == [
        "2026-01-13",
        "2026-02-10",
        "2026-03-10",
        "2026-04-14",
        "2026-05-12",
        "2026-06-09",
    ]
    assert "2026-04-14 10:00-11:00  Monthly planning" in out.splitlines()


def test_expand_shows_times_in_the_requested_zone_or_utc() -> None:
    _, new_york, _ = _run(
        "expand", TEAM, "--from", "2026-01-13", "--to", "2026-01-13", "--tz", "America/New_York"
    )
    assert new_york == "2026-01-13 03:00-04:00  Monthly planning\n"
    _, utc, _ = _run("expand", TEAM, "--from", "2026-01-13", "--to", "2026-01-13")
    assert utc == "2026-01-13 08:00-09:00  Monthly planning\n"


def test_expand_window_includes_whole_first_and_last_day() -> None:
    _, out, _ = _run(
        "expand", TEAM, "--from", "2026-02-10", "--to", "2026-03-10", "--tz", "Europe/Kyiv"
    )
    assert [line[:10] for line in out.splitlines()] == ["2026-02-10", "2026-03-10"]
    _, out, _ = _run(
        "expand", TEAM, "--from", "2026-02-11", "--to", "2026-03-09", "--tz", "Europe/Kyiv"
    )
    assert out == ""


def test_expand_prints_all_day_spans_and_skips_cancelled_events() -> None:
    _, out, _ = _run("expand", TEAM, "--from", "2026-01-01", "--to", "2026-12-31")
    lines = out.splitlines()
    assert "2026-05-18..2026-05-19 all day  Offsite, Lviv" in lines
    assert not any("Retro" in line for line in lines)


def test_expand_reports_missing_files_and_bad_windows() -> None:
    code, out, err = _run("expand", "nowhere.ics", "--from", "2026-01-01", "--to", "2026-01-31")
    assert (code, out) == (1, "")
    assert err.startswith("recurkit: error: cannot read nowhere.ics")
    code, _, err = _run("expand", TEAM, "--from", "2026-02-01", "--to", "2026-01-31")
    assert code == 1
    assert "before --from" in err
    code, _, err = _run(
        "expand", TEAM, "--from", "2026-01-01", "--to", "2026-01-31", "--tz", "Mars/Base"
    )
    assert code == 1
    assert "Mars/Base" in err


def test_expand_rejects_malformed_dates_as_usage_errors(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main(["expand", TEAM, "--from", "01.01.2026", "--to", "2026-01-31"])
    assert caught.value.code == 2
    assert "expected a date like 2026-01-31" in capsys.readouterr().err


def test_expand_accepts_the_last_day_of_the_calendar() -> None:
    assert _run("expand", TEAM, "--from", "9999-12-31", "--to", "9999-12-31") == (0, "", "")


def test_expand_lists_events_on_the_last_day_of_the_calendar(tmp_path: Path) -> None:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:x"]
    for uid, start in (("late", "99991229T220000"), ("later", "99991230T230000Z")):
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"SUMMARY:{uid}",
            f"DTSTART:{start}",
            "DURATION:PT30M",
            "RRULE:FREQ=DAILY",
            "END:VEVENT",
        ]
    path = tmp_path / "late.ics"
    path.write_text("\n".join([*lines, "END:VCALENDAR", ""]), "utf-8")
    code, out, err = _run("expand", str(path), "--from", "9999-12-31", "--to", "9999-12-31")
    assert (code, err) == (0, "")
    assert out.splitlines() == ["9999-12-31 22:00-22:30  late", "9999-12-31 23:00-23:30  later"]


def test_expand_reports_a_file_that_is_not_utf_8(tmp_path: Path) -> None:
    legacy = tmp_path / "cp1251.ics"
    text = (
        "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:x\nBEGIN:VEVENT\nUID:a\n"
        "SUMMARY:Лекція\nDTSTART:20260105T090000\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    legacy.write_bytes(text.encode("cp1251"))
    code, out, err = _run("expand", str(legacy), "--from", "2026-01-01", "--to", "2026-01-31")
    assert (code, out) == (1, "")
    assert err.startswith("recurkit: error: cannot read")
    assert str(legacy) in err and "UTF-8" in err


def _calendar(tmp_path: Path, *events: tuple[str, ...]) -> str:
    body = "".join(
        "BEGIN:VEVENT\n" + "".join(line + "\n" for line in lines) + "END:VEVENT\n"
        for lines in events
    )
    path = tmp_path / "calendar.ics"
    path.write_text(f"BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:x\n{body}END:VCALENDAR\n", "utf-8")
    return str(path)


def test_expand_lists_rows_in_the_order_of_their_instants_across_a_dst_fold(
    tmp_path: Path,
) -> None:
    path = _calendar(
        tmp_path,
        ("UID:a", "DTSTART:20261101T053000Z", "SUMMARY:first pass"),
        ("UID:b", "DTSTART:20261101T061000Z", "SUMMARY:second pass"),
    )
    _, out, _ = _run(
        "expand", path, "--from", "2026-11-01", "--to", "2026-11-01", "--tz", "America/New_York"
    )
    assert out.splitlines() == [
        "2026-11-01 01:30-01:30  first pass",
        "2026-11-01 01:10-01:10  second pass",
    ]


def test_expand_keeps_an_override_that_is_not_cancelled_in_a_cancelled_series(
    tmp_path: Path,
) -> None:
    master = ("UID:a", "DTSTART:20260105T090000Z", "DURATION:PT1H", "RRULE:FREQ=DAILY;COUNT=3")
    path = _calendar(
        tmp_path,
        (*master, "STATUS:CANCELLED", "SUMMARY:standup"),
        (
            "UID:a",
            "RECURRENCE-ID:20260106T090000Z",
            "DTSTART:20260106T100000Z",
            "DURATION:PT1H",
            "SUMMARY:moved",
        ),
        ("UID:a", "RECURRENCE-ID:20260107T090000Z", "DTSTART:20260107T090000Z", "STATUS:CANCELLED"),
    )
    _, out, _ = _run("expand", path, "--from", "2026-01-01", "--to", "2026-01-10")
    assert out == "2026-01-06 10:00-11:00  moved\n"
