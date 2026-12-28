from pathlib import Path

import check_allowed_imports
import check_no_comments

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "ingestion import is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return check_allowed_imports.check_file(path, tmp_path)


def test_forbidden_extract_import_of_load(tmp_path: Path) -> None:
    findings = findings_for(tmp_path, "ingestion/src/extract.py", "from load import load\n")
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def test_allowed_current_import(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path,
        "ingestion/src/load.py",
        "from extract import list_extracted_files\n",
    )
    assert findings == []


def test_extract_can_import_sources(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path, "ingestion/src/extract.py", "from sources.source import Source\n"
    )
    assert findings == []


def test_sources_cannot_import_manifest(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path, "ingestion/src/sources/source.py", "from manifest import load_manifest\n"
    )
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def test_manifest_can_import_source_implementations(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path,
        "ingestion/src/manifest.py",
        "from sources.filesystem import FilesystemSource\nfrom sources.rest import RestSource\n",
    )
    assert findings == []


def test_extract_cannot_import_source_implementation(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path, "ingestion/src/extract.py", "from sources.rest import RestSource\n"
    )
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def test_source_implementation_cannot_import_another(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path,
        "ingestion/src/sources/rest.py",
        "from sources.filesystem import FilesystemSource\n",
    )
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def test_extract_cannot_import_warehouse(tmp_path: Path) -> None:
    findings = findings_for(
        tmp_path, "ingestion/src/extract.py", "from warehouse import write_dataset\n"
    )
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def test_clean_repo_passes() -> None:
    assert check_allowed_imports.check_tree(ROOT) == []
