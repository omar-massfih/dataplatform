from pathlib import Path

import check_dbt_project

ROOT = Path(__file__).resolve().parents[2]
PROJECT = """
name: transformation
models:
  transformation:
    staging:
      +materialized: view
      +schema: staging
    marts:
      +materialized: table
      +schema: marts
"""


def write_project(root: Path, text: str) -> None:
    path = root / "transformation" / "dbt_project.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_project_config_is_forbidden(tmp_path: Path) -> None:
    write_project(
        tmp_path,
        """
name: transformation
models:
  transformation:
    staging:
      +materialized: table
      +schema: staging
    marts:
      +materialized: table
      +schema: marts
""",
    )
    findings = check_dbt_project.check_tree(tmp_path)
    messages = []
    for item in findings:
        messages.append(item.message)
    assert messages == [check_dbt_project.MESSAGE]


def test_project_config_is_clean(tmp_path: Path) -> None:
    write_project(tmp_path, PROJECT)
    assert check_dbt_project.check_tree(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_dbt_project.check_tree(ROOT) == []
