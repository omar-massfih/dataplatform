from __future__ import annotations

from pathlib import Path

import check_broad_except
import check_no_comments
import pytest

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "catch Exception only at the top"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_broad_except.check_file(path, tmp_path)


def assert_message(tmp_path: Path, name: str, text: str) -> None:
    findings = findings_for(tmp_path, name, text)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE]


def assert_clean(tmp_path: Path, name: str, text: str) -> None:
    assert findings_for(tmp_path, name, text) == []


@pytest.mark.parametrize(
    "text",
    [
        "def run():\n    try:\n        work()\n    except Exception:\n        raise\n",
        "def run():\n    try:\n        work()\n    except:\n        raise\n",
        "def run():\n    try:\n        work()\n    except BaseException:\n        raise\n",
        (
            "def run():\n    try:\n        work()\n"
            "    except (ValueError, Exception):\n        raise\n"
        ),
        "def run():\n    try:\n        work()\n    except builtins.Exception:\n        raise\n",
        "async def run():\n    try:\n        work()\n    except Exception:\n        raise\n",
        (
            "class Job:\n    def run(self):\n        try:\n            work()\n"
            "        except Exception:\n            raise\n"
        ),
        "def run():\n    try:\n        work()\n    except* Exception:\n        raise\n",
    ],
)
def test_broad_except_inside_code_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "broad.py", text)


@pytest.mark.parametrize(
    "text",
    [
        "try:\n    work()\nexcept Exception:\n    raise\n",
        (
            'if __name__ == "__main__":\n    try:\n        work()\n'
            "    except Exception:\n        raise\n"
        ),
        "def run():\n    try:\n        work()\n    except FileNotFoundError:\n        raise\n",
        "def run():\n    try:\n        work()\n    except ValueError as err:\n        raise err\n",
    ],
)
def test_allowed_except_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "clean.py", text)


def test_clean_repo_passes() -> None:
    assert check_broad_except.check_tree(ROOT) == []
