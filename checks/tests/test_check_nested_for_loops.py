from pathlib import Path

import check_nested_for_loops
import check_no_comments
import pytest

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "nested for loop is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_nested_for_loops.check_file(path, tmp_path)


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
        "for row in rows:\n    for item in row:\n        pass\n",
        "for row in rows:\n    if row:\n        for item in row:\n            pass\n",
        "for row in rows:\n    pass\nelse:\n    for item in items:\n        pass\n",
        (
            "async def load() -> None:\n"
            "    async for row in rows:\n"
            "        for item in row:\n"
            "            pass\n"
        ),
    ],
)
def test_nested_for_loop_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "nested.py", text)


def test_triple_nested_for_loop_is_forbidden(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path,
        "triple.py",
        "for a in rows:\n    for b in a:\n        for c in b:\n            pass\n",
    )
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE, MESSAGE]


@pytest.mark.parametrize(
    "text",
    [
        "for item in items:\n    pass\nfor other in others:\n    pass\n",
        "for item in items:\n    values.append(item)\n",
        (
            "def outer() -> None:\n"
            "    for item in items:\n"
            "        pass\n"
            "\n"
            "def inner() -> None:\n"
            "    for other in others:\n"
            "        pass\n"
        ),
        (
            "for item in items:\n"
            "    def inner() -> None:\n"
            "        for other in others:\n"
            "            pass\n"
        ),
        "while True:\n    for item in items:\n        pass\n",
    ],
)
def test_code_without_nested_for_loop_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "clean.py", text)


def test_clean_repo_passes() -> None:
    assert check_nested_for_loops.check_tree(ROOT) == []
