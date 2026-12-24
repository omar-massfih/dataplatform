from pathlib import Path

import check_dbt_architecture
import check_no_comments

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
SOURCES = """
sources:
  - name: holidays_transform
    schema: holidays_transform
    tables:
      - name: public_holidays
"""
STAGING = """
select
    date,
    local_name,
    valid_from,
    valid_to
from {{ source('holidays_transform', 'public_holidays') }}
where valid_to is null
"""
DIM_DATE = """
select
    date,
    local_name,
    count(*) as holiday_count
from {{ ref('stg_holidays__public_holidays') }}
group by date, local_name
"""
MACRO = """
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name }}
{%- endmacro %}
"""


def write_file(root: Path, path: Path, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def write_clean_tree(root: Path) -> None:
    write_file(root, Path("transformation") / "dbt_project.yml", PROJECT)
    write_file(root, Path("transformation") / "macros" / "generate_schema_name.sql", MACRO)
    write_file(root, Path("transformation") / "models" / "staging" / "sources.yml", SOURCES)
    write_file(
        root,
        Path("transformation") / "models" / "staging" / "stg_holidays__public_holidays.sql",
        STAGING,
    )
    write_file(root, Path("transformation") / "models" / "marts" / "dim_date.sql", DIM_DATE)


def messages(findings: list[check_no_comments.Finding]) -> list[str]:
    found = []
    for item in findings:
        found.append(item.message)
    return found


def test_clean_tree_passes(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    assert check_dbt_architecture.check_tree(tmp_path) == []


def test_staging_join_is_forbidden(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "stg_holidays__public_holidays.sql",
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
    assert check_dbt_architecture.STAGING_JOIN_MESSAGE in messages(
        check_dbt_architecture.check_tree(tmp_path)
    )


def test_staging_ref_is_forbidden(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "stg_holidays__public_holidays.sql",
        """
select
    date,
    local_name
from {{ ref('dim_date') }}
where valid_to is null
""",
    )
    found = messages(check_dbt_architecture.check_tree(tmp_path))
    assert check_dbt_architecture.STAGING_REF_MESSAGE in found
    assert check_dbt_architecture.STAGING_SOURCE_MESSAGE in found


def test_staging_must_keep_current_rows(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "stg_holidays__public_holidays.sql",
        """
select
    date,
    local_name
from {{ source('holidays_transform', 'public_holidays') }}
""",
    )
    assert messages(check_dbt_architecture.check_tree(tmp_path)) == [
        check_dbt_architecture.STAGING_CURRENT_MESSAGE
    ]


def test_staging_must_read_transform_source(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "stg_holidays__public_holidays.sql",
        """
select
    date,
    local_name
from {{ source('holidays_load', 'public_holidays') }}
where valid_to is null
""",
    )
    assert messages(check_dbt_architecture.check_tree(tmp_path)) == [
        check_dbt_architecture.STAGING_SOURCE_MESSAGE
    ]


def test_marts_source_is_forbidden(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "marts" / "dim_date.sql",
        """
select
    date,
    local_name
from {{ source('holidays_transform', 'public_holidays') }}
""",
    )
    found = messages(check_dbt_architecture.check_tree(tmp_path))
    assert check_dbt_architecture.MARTS_SOURCE_MESSAGE in found
    assert check_dbt_architecture.MARTS_REF_MESSAGE in found


def test_fact_must_join_dim_date(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "marts" / "fct_trips.sql",
        """
select
    date,
    local_name
from {{ ref('stg_holidays__public_holidays') }}
""",
    )
    assert check_dbt_architecture.FACT_DATE_MESSAGE in messages(
        check_dbt_architecture.check_tree(tmp_path)
    )


def test_gold_model_path_is_forbidden(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "gold" / "dim_date.sql",
        DIM_DATE,
    )
    assert check_dbt_architecture.PATH_MESSAGE in messages(
        check_dbt_architecture.check_tree(tmp_path)
    )


def test_staging_model_name_is_forbidden(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "holidays.sql",
        STAGING,
    )
    assert check_dbt_architecture.STAGING_NAME_MESSAGE in messages(
        check_dbt_architecture.check_tree(tmp_path)
    )


def test_load_source_name_is_forbidden(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "sources.yml",
        """
sources:
  - name: holidays_load
    schema: holidays_load
    tables:
      - name: public_holidays
""",
    )
    assert check_dbt_architecture.SOURCE_NAME_MESSAGE in messages(
        check_dbt_architecture.check_tree(tmp_path)
    )


def test_missing_schema_macro_is_forbidden(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    (tmp_path / "transformation" / "macros" / "generate_schema_name.sql").unlink()
    assert messages(check_dbt_architecture.check_tree(tmp_path)) == [
        check_dbt_architecture.SCHEMA_MESSAGE
    ]


def test_staging_select_star_is_forbidden(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "staging" / "stg_holidays__public_holidays.sql",
        """
select *
from {{ source('holidays_transform', 'public_holidays') }}
where valid_to is null
""",
    )
    assert messages(check_dbt_architecture.check_tree(tmp_path)) == [
        check_dbt_architecture.STAR_MESSAGE
    ]


def test_marts_select_star_is_forbidden(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
    write_file(
        tmp_path,
        Path("transformation") / "models" / "marts" / "dim_date.sql",
        """
select *
from {{ ref('stg_holidays__public_holidays') }}
""",
    )
    assert messages(check_dbt_architecture.check_tree(tmp_path)) == [
        check_dbt_architecture.STAR_MESSAGE
    ]


def test_table_star_is_forbidden(tmp_path: Path) -> None:
    write_clean_tree(tmp_path)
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
    assert messages(check_dbt_architecture.check_tree(tmp_path)) == [
        check_dbt_architecture.STAR_MESSAGE
    ]


def test_clean_repo_passes() -> None:
    assert check_dbt_architecture.check_tree(ROOT) == []
