from pathlib import Path

import check_empty_init
import check_no_comments
import pytest

ROOT = Path(__file__).resolve().parents[1]
MESSAGE = "empty __init__.py is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return check_empty_init.check_file(path, tmp_path)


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
        "",
        "\n",
        "   \n\t\n",
    ],
)
def test_empty_init_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "__init__.py", text)


def test_nested_empty_init_is_forbidden(tmp_path: Path) -> None:
    assert_message(tmp_path, "ingestion/ingestion_runner/__init__.py", "")


@pytest.mark.parametrize(
    "text",
    [
        "from ingestion.manifest import load_manifest\n",
        "VALUE = 1\n",
    ],
)
def test_nonempty_init_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "__init__.py", text)


def test_other_empty_file_is_clean(tmp_path: Path) -> None:
    assert_clean(tmp_path, "manifest.py", "")


def test_venv_empty_init_is_skipped(tmp_path: Path) -> None:
    skipped = tmp_path / ".venv" / "pkg" / "__init__.py"
    skipped.parent.mkdir(parents=True)
    skipped.write_text("", encoding="utf-8")
    kept = tmp_path / "pkg" / "__init__.py"
    kept.parent.mkdir()
    kept.write_text("", encoding="utf-8")
    findings = check_empty_init.check_tree(tmp_path)
    paths = []
    for finding in findings:
        paths.append(finding.path)
    assert paths == ["pkg/__init__.py"]


def test_clean_repo_passes() -> None:
    assert check_empty_init.check_tree(ROOT) == []
