from pathlib import Path

import check_nesting
import check_no_comments
import pytest

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "nesting is too deep"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_nesting.check_file(path, tmp_path)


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
        (
            "for resource in resources:\n"
            "    if isinstance(resource, str):\n"
            "        if not resource:\n"
            "            raise ValueError\n"
        ),
        "if ready:\n    if item:\n        if item.name:\n            use(item)\n",
        (
            "with connect() as conn:\n"
            "    with conn.cursor() as cursor:\n"
            "        for item in cursor:\n"
            "            use(item)\n"
        ),
    ],
)
def test_deep_nesting_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "nested.py", text)


@pytest.mark.parametrize(
    "text",
    [
        (
            "for resource in resources:\n"
            "    if not isinstance(resource, str):\n"
            "        cleaned.append(resource)\n"
            "        continue\n"
            "    if not resource:\n"
            "        raise ValueError\n"
        ),
        "if ready:\n    if item:\n        use(item)\n",
        "for item in items:\n    if item:\n        use(item)\n",
        "def load() -> None:\n    if ready:\n        if item:\n            use(item)\n",
    ],
)
def test_shallow_nesting_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "clean.py", text)


def test_clean_repo_passes() -> None:
    assert check_nesting.check_tree(ROOT) == []
