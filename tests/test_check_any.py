from pathlib import Path

import check_any
import check_no_comments
import pytest

ROOT = Path(__file__).resolve().parents[1]
MESSAGE = "Any is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_any.check_file(path, tmp_path)


def assert_message(tmp_path: Path, name: str, text: str) -> None:
    findings = findings_for(tmp_path, name, text)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert MESSAGE in messages


def assert_clean(tmp_path: Path, name: str, text: str) -> None:
    assert findings_for(tmp_path, name, text) == []


@pytest.mark.parametrize(
    "text",
    [
        "from typing import Any\n",
        "from typing import Any, NamedTuple\n",
        "def load(value: Any) -> None:\n    return\n",
        "client: Any\n",
        "value = cast(Any, item)\n",
        "import typing\nx = typing.Any\n",
    ],
)
def test_any_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "any.py", text)


@pytest.mark.parametrize(
    "text",
    [
        "from typing import NamedTuple\n",
        "def load(value: object) -> None:\n    return\n",
        "name = 'Any'\n",
        "from ingestion.manifest import load_manifest\n",
    ],
)
def test_code_without_any_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "plain.py", text)


def test_clean_repo_passes() -> None:
    assert check_any.check_tree(ROOT) == []
