from pathlib import Path

import check_no_comments
import check_set_comprehension
import pytest

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "set comprehension is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_set_comprehension.check_file(path, tmp_path)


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
        "values = {item for item in items}\n",
        "values = {item for item in items if item}\n",
        "values = {item for row in rows for item in row}\n",
    ],
)
def test_set_comprehension_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "comp.py", text)


def test_nested_set_comprehension_is_forbidden(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path,
        "nested.py",
        "values = {item for row in rows for item in {part for part in row}}\n",
    )
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE, MESSAGE]


@pytest.mark.parametrize(
    "text",
    [
        "values = set()\nfor item in items:\n    values.add(item)\n",
        "values = {1, 2, 3}\n",
        "values = (item for item in items)\n",
        "values = [item for item in items]\n",
        "values = {item: item for item in items}\n",
    ],
)
def test_code_without_set_comprehension_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "clean.py", text)


def test_clean_repo_passes() -> None:
    assert check_set_comprehension.check_tree(ROOT) == []
