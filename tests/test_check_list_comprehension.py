from pathlib import Path

import check_list_comprehension
import check_no_comments
import pytest

ROOT = Path(__file__).resolve().parents[1]
MESSAGE = "list comprehension is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_list_comprehension.check_file(path, tmp_path)


def assert_message(tmp_path: Path, name: str, text: str) -> None:
    findings = findings_for(tmp_path, name, text)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def assert_clean(tmp_path: Path, name: str, text: str) -> None:
    assert findings_for(tmp_path, name, text) == []


@pytest.mark.parametrize(
    "text",
    [
        "values = [item for item in items]\n",
        "values = [item for item in items if item]\n",
        "values = [item for row in rows for item in row]\n",
    ],
)
def test_list_comprehension_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "comp.py", text)


def test_nested_list_comprehension_is_forbidden(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path,
        "nested.py",
        "values = [[item for item in row] for row in rows]\n",
    )
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE, MESSAGE]


@pytest.mark.parametrize(
    "text",
    [
        "values = []\nfor item in items:\n    values.append(item)\n",
        "values = [1, 2, 3]\n",
        "values = (item for item in items)\n",
        "values = {item for item in items}\n",
        "values = {item: item for item in items}\n",
    ],
)
def test_code_without_list_comprehension_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "clean.py", text)


def test_clean_repo_passes() -> None:
    assert check_list_comprehension.check_tree(ROOT) == []
