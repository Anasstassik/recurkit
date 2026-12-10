import pytest

from tools.buglab import Defect, check, load_defects

DEFECTS = load_defects()


def test_bug_lab_has_thirty_eight_defects_with_unique_targets() -> None:
    assert len(DEFECTS) == 38
    assert len({(defect.file, defect.edits) for defect in DEFECTS}) == 38


@pytest.mark.process
@pytest.mark.parametrize("defect", DEFECTS, ids=[defect.name for defect in DEFECTS])
def test_each_injected_defect_is_caught_by_its_tests(defect: Defect) -> None:
    outcome = check(defect)
    assert outcome.caught, f"{defect.title}: {outcome.report}"
