from pathlib import Path

import check_import_aliases
import check_no_comments
import pytest

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "import alias is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_import_aliases.check_file(path, tmp_path)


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
        "import ingestion.manifest as manifest\n",
        "from ingestion.manifest import load_manifest as read_manifest\n",
        "from ingestion.extract import extract as run_extract\n",
        "from .manifest import load_manifest as read_manifest\n",
    ],
)
def test_import_alias_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "alias.py", text)


@pytest.mark.parametrize(
    "text",
    [
        "from __future__ import annotations\n",
        "from ingestion.manifest import ManifestError, Source, load_manifest\n",
        "import ingestion.manifest\n",
        "from ingestion.extract import extract\n",
        "from .manifest import load_manifest\n",
        "from ingestion.manifest import *\n",
    ],
)
def test_import_without_alias_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "plain.py", text)


def test_clean_repo_passes() -> None:
    assert check_import_aliases.check_tree(ROOT) == []
