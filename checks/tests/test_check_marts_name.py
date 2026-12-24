from pathlib import Path

import check_marts_name

ROOT = Path(__file__).resolve().parents[2]
MARTS = """
select
    date,
    local_name
from {{ ref('stg_holidays__public_holidays') }}
"""


def write_marts(root: Path, name: str) -> None:
    path = root / "transformation" / "models" / "marts" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(MARTS, encoding="utf-8")


def test_marts_model_name_is_forbidden(tmp_path: Path) -> None:
    write_marts(tmp_path, "holidays.sql")
    findings = check_marts_name.check_tree(tmp_path)
    messages = []
    for item in findings:
        messages.append(item.message)
    assert messages == [check_marts_name.MESSAGE]


def test_marts_model_name_is_clean(tmp_path: Path) -> None:
    write_marts(tmp_path, "dim_date.sql")
    assert check_marts_name.check_tree(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_marts_name.check_tree(ROOT) == []
