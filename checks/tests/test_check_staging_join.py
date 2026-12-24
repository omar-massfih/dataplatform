from pathlib import Path

import check_staging_join

ROOT = Path(__file__).resolve().parents[2]


def write_staging(root: Path, text: str) -> None:
    path = root / "transformation" / "models" / "staging" / "stg_holidays__public_holidays.sql"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_staging_join_is_forbidden(tmp_path: Path) -> None:
    write_staging(
        tmp_path,
        """
select
    holidays.date,
    holidays.local_name
from {{ source('holidays_transform', 'public_holidays') }} as holidays
join {{ source('holidays_transform', 'public_holidays') }} as other
  on holidays.date = other.date
where valid_to is null
""",
    )
    findings = check_staging_join.check_tree(tmp_path)
    messages = []
    for item in findings:
        messages.append(item.message)
    assert messages == [check_staging_join.MESSAGE]


def test_staging_without_join_is_clean(tmp_path: Path) -> None:
    write_staging(
        tmp_path,
        """
select
    date,
    local_name
from {{ source('holidays_transform', 'public_holidays') }}
where valid_to is null
""",
    )
    assert check_staging_join.check_tree(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_staging_join.check_tree(ROOT) == []
