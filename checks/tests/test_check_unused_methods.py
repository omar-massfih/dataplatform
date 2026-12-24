from pathlib import Path

import check_no_comments
import check_unused_methods
import pytest

ROOT = Path(__file__).resolve().parents[2]
FUNCTION_MESSAGE = "unused function is forbidden"
METHOD_MESSAGE = "unused method is forbidden"


def write_file(tmp_path: Path, name: str, text: str) -> None:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def findings_for(tmp_path: Path) -> list[check_no_comments.Finding]:
    return check_unused_methods.check_tree(tmp_path)


def test_unused_function_is_forbidden(tmp_path: Path) -> None:
    write_file(tmp_path, "mod.py", "def unused() -> None:\n    return\n")
    findings = findings_for(tmp_path)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [FUNCTION_MESSAGE]


def test_unused_method_is_forbidden(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        "mod.py",
        "class Bucket:\n    def unused(self) -> None:\n        return\n",
    )
    findings = findings_for(tmp_path)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [METHOD_MESSAGE]


def test_used_function_is_clean(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        "mod.py",
        "def used() -> None:\n    return\n\nused()\n",
    )
    assert findings_for(tmp_path) == []


def test_used_method_is_clean(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        "mod.py",
        "class Bucket:\n    def write(self) -> None:\n        return\n\nBucket().write()\n",
    )
    assert findings_for(tmp_path) == []


def test_function_used_from_another_file_is_clean(tmp_path: Path) -> None:
    write_file(tmp_path, "mod.py", "def used() -> None:\n    return\n")
    write_file(tmp_path, "caller.py", "from mod import used\n\nused()\n")
    assert findings_for(tmp_path) == []


@pytest.mark.parametrize(
    "text",
    [
        "def test_example() -> None:\n    return\n",
        "@pytest.fixture\ndef holidays_api() -> None:\n    return\n",
        "class Handler:\n    def do_GET(self) -> None:\n        return\n",
        "class Handler:\n    def log_message(self) -> None:\n        return\n",
        "class Visitor:\n    def visit_Import(self) -> None:\n        return\n",
        "class Bucket:\n    def __init__(self) -> None:\n        return\n",
    ],
)
def test_framework_function_is_clean(tmp_path: Path, text: str) -> None:
    write_file(tmp_path, "mod.py", text)
    assert findings_for(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_unused_methods.check_tree(ROOT) == []
