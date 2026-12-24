from pathlib import Path

import check_staging_source

ROOT = Path(__file__).resolve().parents[2]


def write_staging(root: Path, text: str) -> None:
    path = root / "transformation" / "models" / "staging" / "stg_holidays__public_holidays.sql"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_staging_must_read_transform_source(tmp_path: Path) -> None:
    write_staging(
        tmp_path,
        """
select
    date,
    local_name
from {{ source('holidays_load', 'public_holidays') }}
where valid_to is null
""",
    )
    findings = check_staging_source.check_tree(tmp_path)
    messages = []
    for item in findings:
        messages.append(item.message)
    assert messages == [check_staging_source.MESSAGE]


def test_staging_transform_source_is_clean(tmp_path: Path) -> None:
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
    assert check_staging_source.check_tree(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_staging_source.check_tree(ROOT) == []
