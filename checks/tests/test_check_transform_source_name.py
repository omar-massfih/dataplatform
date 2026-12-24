from pathlib import Path

import check_transform_source_name

ROOT = Path(__file__).resolve().parents[2]


def write_sources(root: Path, text: str) -> None:
    path = root / "transformation" / "models" / "staging" / "sources.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_load_source_name_is_forbidden(tmp_path: Path) -> None:
    write_sources(
        tmp_path,
        """
sources:
  - name: holidays_load
    schema: holidays_load
    tables:
      - name: public_holidays
""",
    )
    findings = check_transform_source_name.check_tree(tmp_path)
    messages = []
    for item in findings:
        messages.append(item.message)
    assert check_transform_source_name.MESSAGE in messages


def test_transform_source_name_is_clean(tmp_path: Path) -> None:
    write_sources(
        tmp_path,
        """
sources:
  - name: holidays_transform
    schema: holidays_transform
    tables:
      - name: public_holidays
""",
    )
    assert check_transform_source_name.check_tree(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_transform_source_name.check_tree(ROOT) == []
