from pathlib import Path

import check_no_comments
import check_private_imports
import pytest

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "private import is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_private_imports.check_file(path, tmp_path)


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
        "from ingestion.manifest import _parse\n",
        "from ingestion.manifest import _parse as parse\n",
        "from ingestion.manifest import Source, _parse\n",
        "import ingestion._internal\n",
        "from ingestion._internal import load\n",
        "from . import _parse\n",
        "from ._internal import load\n",
        "from ingestion.manifest import __hidden\n",
    ],
)
def test_private_import_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "private.py", text)


@pytest.mark.parametrize(
    "text",
    [
        "from __future__ import annotations\n",
        "from ingestion.manifest import ManifestError, Source, load_manifest\n",
        "import ingestion.manifest\n",
        "from ingestion.manifest import load_manifest as read_manifest\n",
        "from .manifest import load_manifest\n",
        "from ingestion.manifest import *\n",
    ],
)
def test_public_import_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "public.py", text)


def test_clean_repo_passes() -> None:
    assert check_private_imports.check_tree(ROOT) == []
