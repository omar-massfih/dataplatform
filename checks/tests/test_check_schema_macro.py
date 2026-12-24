from pathlib import Path

import check_schema_macro

ROOT = Path(__file__).resolve().parents[2]
MACRO = """
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name }}
{%- endmacro %}
"""


def test_missing_schema_macro_is_forbidden(tmp_path: Path) -> None:
    path = tmp_path / "transformation"
    path.mkdir()
    findings = check_schema_macro.check_tree(tmp_path)
    messages = []
    for item in findings:
        messages.append(item.message)
    assert messages == [check_schema_macro.MESSAGE]


def test_schema_macro_is_clean(tmp_path: Path) -> None:
    path = tmp_path / "transformation" / "macros" / "generate_schema_name.sql"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(MACRO, encoding="utf-8")
    assert check_schema_macro.check_tree(tmp_path) == []


def test_clean_repo_passes() -> None:
    assert check_schema_macro.check_tree(ROOT) == []
