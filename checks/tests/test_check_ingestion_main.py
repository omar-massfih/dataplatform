from pathlib import Path

import check_ingestion_main

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "only main.py is allowed at the top of ingestion"


def write_file(root: Path, path: Path, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def messages_for(root: Path) -> list[str]:
    findings = check_ingestion_main.check_tree(root)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    return messages


def test_top_level_module_is_forbidden(tmp_path: Path) -> None:
    write_file(tmp_path, Path("ingestion") / "main.py", "from run import run\n")
    write_file(tmp_path, Path("ingestion") / "run.py", "def run(path: str) -> None:\n    return\n")
    assert messages_for(tmp_path) == [MESSAGE]


def test_src_module_is_clean(tmp_path: Path) -> None:
    write_file(tmp_path, Path("ingestion") / "main.py", "from run import run\n")
    write_file(
        tmp_path,
        Path("ingestion") / "src" / "run.py",
        "def run(path: str) -> None:\n    return\n",
    )
    assert check_ingestion_main.check_tree(tmp_path) == []


def test_test_module_is_clean(tmp_path: Path) -> None:
    write_file(tmp_path, Path("ingestion") / "main.py", "from run import run\n")
    write_file(
        tmp_path,
        Path("ingestion") / "tests" / "test_run.py",
        "def test_run() -> None:\n    return\n",
    )
    assert check_ingestion_main.check_tree(tmp_path) == []


def test_missing_main_is_forbidden(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        Path("ingestion") / "src" / "run.py",
        "def run(path: str) -> None:\n    return\n",
    )
    findings = check_ingestion_main.check_tree(tmp_path)
    paths = []
    for finding in findings:
        paths.append(finding.path)
    assert paths == ["ingestion/main.py"]
    assert messages_for(tmp_path) == [MESSAGE]


def test_clean_repo_passes() -> None:
    assert check_ingestion_main.check_tree(ROOT) == []
