from pathlib import Path

import check_marts_ref

ROOT = Path(__file__).resolve().parents[2]


def write_marts(root: Path, text: str) -> None:
    path = root / "transformation" / "models" / "marts" / "dim_date.sql"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_marts_must_read_staging_or_marts(tmp_path: Path) -> None:
    write_marts(
        tmp_path,
        """
select
    date,
    local_name
from {{ source('holidays_transform', 'public_holidays') }}
""",
    )
    findings = check_marts_ref.check_tree(tmp_path)
    messages = []
    for item in findings:
        messages.append(item.message)
    assert messages == [check_marts_ref.MESSAGE]


def test_marts_ref_is_clean(tmp_path: Path) -> None:
    write_marts(
        tmp_path,
        """
select
    date,
    local_name
from {{ ref('stg_holidays__public_holidays') }}
""",
    )
    assert check_marts_ref.check_tree(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_marts_ref.check_tree(ROOT) == []
