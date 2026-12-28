from __future__ import annotations

from pathlib import Path

import check_no_comments
import pytest

ROOT = Path(__file__).resolve().parents[2]


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_no_comments.check_file(path, tmp_path)


def assert_message(tmp_path: Path, name: str, text: str, message: str) -> None:
    findings = findings_for(tmp_path, name, text)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [message]


def assert_clean(tmp_path: Path, name: str, text: str) -> None:
    assert findings_for(tmp_path, name, text) == []


def test_python_comment_is_forbidden(tmp_path: Path) -> None:
    assert_message(tmp_path, "commented.py", "value = 1  # keep\n", "comment is forbidden")


def test_python_without_comment_is_clean(tmp_path: Path) -> None:
    assert_clean(tmp_path, "mod.py", "value = 1\nvalue = 2\n")


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("module.py", '"""module"""\nvalue = 1\n'),
        ("function.py", 'def run():\n    """function"""\n    return 1\n'),
        ("klass.py", 'class Item:\n    """class"""\n    value = 1\n'),
        ("async_fn.py", 'async def run():\n    """async"""\n    return 1\n'),
    ],
)
def test_python_docstring_is_forbidden(tmp_path: Path, name: str, text: str) -> None:
    assert_message(tmp_path, name, text, "docstring is forbidden")


def test_python_strings_are_not_docstrings_or_comments(tmp_path: Path) -> None:
    assert_clean(
        tmp_path,
        "strings.py",
        'value = "# not a comment"\n'
        "def run():\n"
        '    text = """not a docstring"""\n'
        "    return text\n"
        'url = "https://example.com/#x"\n',
    )


def test_python_shebang_is_allowed(tmp_path: Path) -> None:
    assert_clean(tmp_path, "script.py", "#!/usr/bin/env python\nvalue = 1\n")


def test_yaml_comment_is_forbidden(tmp_path: Path) -> None:
    assert_message(tmp_path, "commented.yaml", "name: demo  # forbidden\n", "comment is forbidden")


def test_yaml_quoted_hash_is_allowed(tmp_path: Path) -> None:
    assert_clean(tmp_path, "quoted.yaml", 'url: "https://example.com/#x"\nplain: value\n')


def test_yaml_block_scalar_hash_is_allowed(tmp_path: Path) -> None:
    assert_clean(tmp_path, "block.yaml", "body: |\n  keep # this hash\nnext: value\n")


def test_toml_comment_is_forbidden(tmp_path: Path) -> None:
    assert_message(
        tmp_path, "commented.toml", 'name = "demo"\n# forbidden\n', "comment is forbidden"
    )


def test_toml_hash_in_string_is_allowed(tmp_path: Path) -> None:
    assert_clean(
        tmp_path,
        "quoted.toml",
        "name = \"value # still string\"\nliteral = '# also string'\n",
    )


def test_toml_hash_in_multiline_string_is_allowed(tmp_path: Path) -> None:
    assert_clean(tmp_path, "multi.toml", 'text = """\n# inside\n"""\nname = "ok"\n')


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("dashed.sql", "select 1; -- forbidden\n"),
        ("block.sql", "select 1; /* forbidden */\n"),
        ("jinja.sql", "select 1; {# forbidden #}\n"),
    ],
)
def test_sql_comment_is_forbidden(tmp_path: Path, name: str, text: str) -> None:
    assert_message(tmp_path, name, text, "comment is forbidden")


def test_sql_comment_markers_in_strings_are_allowed(tmp_path: Path) -> None:
    assert_clean(
        tmp_path,
        "quoted.sql",
        "select '-- not a comment', '/* still string */';\n",
    )


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("Dockerfile", "FROM python:3.13\n# forbidden\n"),
        ("run.sh", "#!/bin/sh\necho hi  # forbidden\n"),
        (".gitignore", ".venv/\n# forbidden\n"),
        ("hook.json", '{\n  "ok": true // forbidden\n}\n'),
    ],
)
def test_config_comment_is_forbidden(tmp_path: Path, name: str, text: str) -> None:
    assert_message(tmp_path, name, text, "comment is forbidden")


def test_shell_shebang_is_allowed(tmp_path: Path) -> None:
    assert_clean(tmp_path, "clean.sh", "#!/bin/sh\necho hi\n")


def test_json_hash_in_string_is_allowed(tmp_path: Path) -> None:
    assert_clean(tmp_path, "clean.json", '{ "url": "https://example.com/#x" }\n')


def test_jinja_comment_is_forbidden(tmp_path: Path) -> None:
    assert_message(tmp_path, "dag.py.j2", "value = 1  {# keep #}\n", "comment is forbidden")


def test_jinja_hash_comment_is_forbidden(tmp_path: Path) -> None:
    assert_message(tmp_path, "dag.py.j2", "value = 1  # keep\n", "comment is forbidden")


def test_jinja_without_comment_is_clean(tmp_path: Path) -> None:
    assert_clean(tmp_path, "dag.py.j2", 'dag_id = "{{ name }}"\n')


def test_unsupported_file_type_fails_closed(tmp_path: Path) -> None:
    assert_message(tmp_path, "notes.txt", "plain text\n", "unsupported file type")


def test_git_file_is_skipped(tmp_path: Path) -> None:
    (tmp_path / ".git").write_text("gitdir: /tmp/repo.git\n", encoding="utf-8")
    (tmp_path / "mod.py").write_text("value = 1\n", encoding="utf-8")
    assert check_no_comments.check_tree(tmp_path) == []


@pytest.mark.parametrize(
    "name",
    ["AGENTS.md", "README.md", ".agents/skills/design-and-implement/SKILL.md"],
)
def test_allowed_markdown_is_permitted(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Title\n\nProse is allowed.\n", encoding="utf-8")
    assert check_no_comments.check_tree(tmp_path) == []


def test_unlisted_markdown_is_forbidden(tmp_path: Path) -> None:
    assert_message(tmp_path, "notes.md", "# Notes\n", "markdown file is not allowed")


def test_nested_markdown_is_forbidden(tmp_path: Path) -> None:
    nested = tmp_path / "docs"
    nested.mkdir()
    (nested / "README.md").write_text("# Nested\n", encoding="utf-8")
    findings = check_no_comments.check_tree(tmp_path)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == ["markdown file is not allowed"]


def test_clean_repo_passes() -> None:
    assert check_no_comments.check_tree(ROOT) == []
