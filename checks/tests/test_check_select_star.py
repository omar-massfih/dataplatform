from pathlib import Path

import check_no_comments
import check_select_star

ROOT = Path(__file__).resolve().parents[2]


def write_file(root: Path, path: Path, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def messages(findings: list[check_no_comments.Finding]) -> list[str]:
    found = []
    for item in findings:
        found.append(item.message)
    return found


def test_staging_select_star_is_forbidden(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "stg_holidays__public_holidays.sql",
        """
select *
from {{ source('holidays_transform', 'public_holidays') }}
where valid_to is null
""",
    )
    findings = check_select_star.check_tree(tmp_path)
    assert messages(findings) == [check_select_star.MESSAGE]


def test_marts_select_star_is_forbidden(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        Path("transformation") / "models" / "marts" / "dim_date.sql",
        """
select *
from {{ ref('stg_holidays__public_holidays') }}
""",
    )
    findings = check_select_star.check_tree(tmp_path)
    assert messages(findings) == [check_select_star.MESSAGE]


def test_table_star_is_forbidden(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "stg_holidays__public_holidays.sql",
        """
select
    holidays.*
from {{ source('holidays_transform', 'public_holidays') }} as holidays
where valid_to is null
""",
    )
    findings = check_select_star.check_tree(tmp_path)
    assert messages(findings) == [check_select_star.MESSAGE]


def test_count_star_is_clean(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        Path("transformation") / "models" / "marts" / "dim_date.sql",
        """
select
    date,
    count(*) as holiday_count
from {{ ref('stg_holidays__public_holidays') }}
group by date
""",
    )
    assert check_select_star.check_tree(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_select_star.check_tree(ROOT) == []
