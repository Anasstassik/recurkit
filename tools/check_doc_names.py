import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ("docs/decisions.md", "docs/design.md", "docs/final-report.md", "README.md")
CODE_NAME = re.compile(r"`([A-Za-z_][\w.]*?)(?:\(\))?`")
PATH = re.compile(r"`((?:[\w.-]+/)*[\w.-]+\.(?:py|toml|ics|yml|md))`")
NOT_CODE = frozenset({"fail_under", "also_copy", "do_not_mutate", "pytest_add_cli_args", "Jn"})


def _files() -> set[str]:
    names: set[str] = set()
    for path in ROOT.rglob("*"):
        if ".git" not in path.parts and path.is_file():
            names.update({path.name, path.stem})
    return names


def _words() -> set[str]:
    words: set[str] = set()
    for folder in ("recurkit", "tests", "tools"):
        for path in (ROOT / folder).rglob("*.py"):
            words.update(re.findall(r"\w+", path.read_text("utf-8")))
    return words


def stale_names() -> list[str]:
    words, files, stale = _words(), _files(), []
    for doc in DOCS:
        text = (ROOT / doc).read_text("utf-8")
        for path in PATH.findall(text):
            exists = any((ROOT / base / path).exists() for base in ("", "recurkit", "tests"))
            if not exists and ("/" in path or path not in files):
                stale.append(f"{doc}: {path}")
        for name in CODE_NAME.findall(text):
            last = name.rsplit(".", 1)[-1]
            if "_" in name or "." in name or (name[:1].isupper() and name[1:2].islower()):
                plain_word = last.isupper() and "_" not in last
                known = last in words or name in files or last in NOT_CODE or plain_word
                if not known:
                    stale.append(f"{doc}: {name}")
    return stale


if __name__ == "__main__":
    found = stale_names()
    print("\n".join(found) or "every name in the documents exists in the code")
    sys.exit(1 if found else 0)
