import tomllib
from pathlib import Path

import recurkit

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def test_package_version_matches_the_project_metadata() -> None:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    assert recurkit.__version__ == project["version"] == "1.0.0"
