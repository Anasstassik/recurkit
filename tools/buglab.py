from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFECTS = ROOT / "tests" / "buglab" / "defects"
COPIED = ("recurkit", "tests", "docs", "pyproject.toml")
SKIPPED = shutil.ignore_patterns("__pycache__", ".hypothesis", ".pytest_cache")
TESTS_FAILED = 1


@dataclass(frozen=True)
class Edit:
    find: str
    replace: str


@dataclass(frozen=True)
class Defect:
    name: str
    title: str
    source: str
    file: str
    edits: tuple[Edit, ...]
    tests: tuple[str, ...]


@dataclass(frozen=True)
class Outcome:
    defect: Defect
    caught: bool
    report: str


def load_defects(folder: Path = DEFECTS) -> list[Defect]:
    defects = []
    for path in sorted(folder.glob("*.toml")):
        data = tomllib.loads(path.read_text("utf-8"))
        edits = tuple(Edit(edit["find"], edit["replace"]) for edit in data["edits"])
        tests = tuple(data["tests"])
        if not edits or not tests:
            raise ValueError(f"{path.name}: a defect needs at least one edit and one test")
        defects.append(Defect(path.stem, data["title"], data["source"], data["file"], edits, tests))
    return defects


def inject(defect: Defect, root: Path) -> None:
    target = root / defect.file
    text = target.read_text("utf-8")
    for edit in defect.edits:
        found = text.count(edit.find)
        if found != 1:
            raise ValueError(
                f"{defect.name}: expected the text once in {defect.file}, found {found}"
            )
        text = text.replace(edit.find, edit.replace)
    target.write_text(text, "utf-8")


def copy_project(destination: Path) -> None:
    for name in COPIED:
        source = ROOT / name
        if source.is_dir():
            shutil.copytree(source, destination / name, ignore=SKIPPED)
        else:
            shutil.copy2(source, destination / name)


def run_tests(root: Path, tests: Sequence[str]) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests]
    return subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)


def check(defect: Defect) -> Outcome:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        copy_project(root)
        inject(defect, root)
        result = run_tests(root, defect.tests)
    lines = result.stdout.strip().splitlines()
    return Outcome(defect, result.returncode == TESTS_FAILED, lines[-1] if lines else result.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inject each known defect and run its tests.")
    parser.add_argument("names", nargs="*", help="defect names or number prefixes; all by default")
    args = parser.parse_args(argv)
    defects = [
        defect
        for defect in load_defects()
        if not args.names or any(defect.name.startswith(name) for name in args.names)
    ]
    escaped = 0
    for defect in defects:
        outcome = check(defect)
        escaped += not outcome.caught
        verdict = "CAUGHT " if outcome.caught else "ESCAPED"
        print(f"{verdict} {defect.name}: {outcome.report}")
    print(f"{len(defects) - escaped} of {len(defects)} defects caught")
    return 1 if escaped else 0


if __name__ == "__main__":
    sys.exit(main())
