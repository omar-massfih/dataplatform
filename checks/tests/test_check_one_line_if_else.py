from pathlib import Path

import check_no_comments
import check_one_line_if_else
import pytest

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "one line if else is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_one_line_if_else.check_file(path, tmp_path)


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
        "value = left if ready else right\n",
        "return 1 if findings else 0\n",
    ],
)
def test_one_line_if_else_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "branch.py", text)


def test_nested_one_line_if_else_is_forbidden(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path,
        "nested.py",
        "value = left if ready else other if fallback else right\n",
    )
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE, MESSAGE]


@pytest.mark.parametrize(
    "text",
    [
        "if ready:\n    value = left\nelse:\n    value = right\n",
        "if findings:\n    raise SystemExit(1)\n",
        "value = left\n",
    ],
)
def test_code_without_one_line_if_else_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "clean.py", text)


def test_clean_repo_passes() -> None:
    assert check_one_line_if_else.check_tree(ROOT) == []
