from pathlib import Path

import check_nested_calls
import check_no_comments
import pytest

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "nested call is forbidden"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_nested_calls.check_file(path, tmp_path)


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
        "source = open_source(load_manifest(path))\n",
        "source = outer(inner(path))\n",
        "source = outer(value=inner(path))\n",
        "source = module.outer(module.inner(path))\n",
        "source = factory()()\n",
        "source = outer(*inner(path))\n",
    ],
)
def test_nested_call_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "nested.py", text)


@pytest.mark.parametrize(
    "text",
    [
        "manifest = load_manifest(path)\nsource = open_source(manifest)\n",
        "value = inner(path)\nsource = outer(value)\n",
        "source = load_manifest(path)\n",
        "source = open_source(manifest)\n",
        "source = path.read_text()\n",
        "values = []\nvalues.append(item)\n",
        "resource(incremental=dlt.sources.incremental(column))\n",
        "loaded_at = datetime.now(ZoneInfo(name))\n",
        "findings.append(Finding(path, 1, message))\n",
        "pipeline(destination=postgres(credentials))\n",
        "header = str(length)\n",
    ],
)
def test_separate_calls_are_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "clean.py", text)


def test_clean_repo_passes() -> None:
    assert check_nested_calls.check_tree(ROOT) == []
