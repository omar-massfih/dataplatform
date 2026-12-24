from pathlib import Path

import check_no_comments
import check_test_config
import pytest

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "tests must not depend on config"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    tests = tmp_path / "ingestion" / "tests"
    tests.mkdir(parents=True)
    path = tests / name
    path.write_text(text, encoding="utf-8")
    return check_test_config.check_file(path, tmp_path)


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
        'load_manifest("ingestion/source_config/holidays.yaml")\n',
        'path = ROOT / "ingestion" / "source_config" / "holidays.yaml"\n',
        'load_manifest("ingestion/pipelines/holidays.yaml")\n',
    ],
)
def test_config_path_in_tests_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "test_source.py", text)


@pytest.mark.parametrize(
    "text",
    [
        'path = tmp_path / "holidays.yaml"\n',
        'path = tmp_path / "missing.yaml"\n',
        "from ingestion.manifest import load_manifest\n",
    ],
)
def test_fixture_yaml_name_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "test_source.py", text)


def test_non_test_file_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "manifest.py"
    path.write_text('load_manifest("ingestion/source_config/holidays.yaml")\n', encoding="utf-8")
    assert check_test_config.check_file(path, tmp_path) == []


def test_ingestion_tests_are_checked(tmp_path: Path) -> None:
    tests = tmp_path / "ingestion" / "tests"
    tests.mkdir(parents=True)
    path = tests / "test_source.py"
    path.write_text('load_manifest("ingestion/source_config/holidays.yaml")\n', encoding="utf-8")
    findings = check_test_config.check_file(path, tmp_path)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def test_transformation_tests_are_checked(tmp_path: Path) -> None:
    tests = tmp_path / "transformation" / "tests"
    tests.mkdir(parents=True)
    path = tests / "test_source.py"
    path.write_text('load_manifest("ingestion/source_config/holidays.yaml")\n', encoding="utf-8")
    findings = check_test_config.check_file(path, tmp_path)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def test_script_tests_are_checked(tmp_path: Path) -> None:
    tests = tmp_path / "checks" / "tests"
    tests.mkdir(parents=True)
    path = tests / "test_source.py"
    path.write_text('load_manifest("ingestion/source_config/holidays.yaml")\n', encoding="utf-8")
    findings = check_test_config.check_file(path, tmp_path)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def test_clean_repo_passes() -> None:
    assert check_test_config.check_tree(ROOT) == []
