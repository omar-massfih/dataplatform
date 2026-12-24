from pathlib import Path

import check_allowed_imports
import check_no_comments

ROOT = Path(__file__).resolve().parents[1]
MESSAGE = "ingestion import is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return check_allowed_imports.check_file(path, tmp_path)


def test_forbidden_extract_import_of_load(tmp_path: Path) -> None:
    findings = findings_for(tmp_path, "ingestion/extract.py", "from ingestion.load import load\n")
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def test_allowed_current_import(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path,
        "ingestion/extract.py",
        "from ingestion.raw import raw_files\n",
    )
    assert findings == []


def test_raw_can_import_bucket(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path, "ingestion/raw.py", "from ingestion.bucket import open_bucket\n"
    )
    assert findings == []


def test_raw_cannot_import_load(tmp_path: Path) -> None:
    findings = findings_for(tmp_path, "ingestion/raw.py", "from ingestion.load import load\n")
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def test_clean_repo_passes() -> None:
    assert check_allowed_imports.check_tree(ROOT) == []
