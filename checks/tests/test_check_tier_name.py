from pathlib import Path

import check_tier_name

ROOT = Path(__file__).resolve().parents[2]
STAGING = """
select
    date,
    local_name
from {{ source('holidays_transform', 'public_holidays') }}
where valid_to is null
"""


def write_file(root: Path, path: Path, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def test_bronze_model_name_is_forbidden(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "stg_bronze__public_holidays.sql",
        STAGING,
    )
    findings = check_tier_name.check_tree(tmp_path)
    messages = []
    for item in findings:
        messages.append(item.message)
    assert messages == [check_tier_name.MESSAGE]


def test_tier_name_is_clean(tmp_path: Path) -> None:
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "stg_holidays__public_holidays.sql",
        STAGING,
    )
    assert check_tier_name.check_tree(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_tier_name.check_tree(ROOT) == []
