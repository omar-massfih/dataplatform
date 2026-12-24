from pathlib import Path

import check_dbt_model_path

ROOT = Path(__file__).resolve().parents[2]
DIM_DATE = """
select
    date,
    local_name
from {{ ref('stg_holidays__public_holidays') }}
"""


def write_file(root: Path, path: Path, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def test_gold_model_path_is_forbidden(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        Path("transformation") / "models" / "gold" / "dim_date.sql",
        DIM_DATE,
    )
    findings = check_dbt_model_path.check_tree(tmp_path)
    messages = []
    for item in findings:
        messages.append(item.message)
    assert messages == [check_dbt_model_path.MESSAGE]


def test_staging_sql_path_is_clean(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "stg_holidays__public_holidays.sql",
        DIM_DATE,
    )
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "sources.yml",
        "sources: []\n",
    )
    assert check_dbt_model_path.check_tree(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_dbt_model_path.check_tree(ROOT) == []
