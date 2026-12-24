from __future__ import annotations

from pathlib import Path

import check_no_comments
import check_recover_except
import pytest

ROOT = Path(__file__).resolve().parents[1]
MESSAGE = "catch an exception only where the program can recover"


def findings_for(tmp_path: Path, name: str, text: str) -> list[check_no_comments.Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_recover_except.check_file(path, tmp_path)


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
        "def run():\n    try:\n        work()\n    except ValueError:\n        raise\n",
        "def run():\n    try:\n        work()\n    except ValueError as err:\n        raise err\n",
        (
            "def run():\n    try:\n        work()\n"
            "    except ValueError as err:\n        raise RuntimeError(err) from err\n"
        ),
        "try:\n    work()\nexcept Exception:\n    raise\n",
        "def run():\n    try:\n        work()\n    except* ValueError:\n        raise\n",
    ],
)
def test_reraise_except_is_forbidden(tmp_path: Path, text: str) -> None:
    assert_message(tmp_path, "reraise.py", text)


@pytest.mark.parametrize(
    "text",
    [
        ("def run():\n    try:\n        work()\n    except ValueError:\n        return None\n"),
        (
            'if __name__ == "__main__":\n    try:\n        work()\n'
            "    except Exception:\n        sys.exit(1)\n"
        ),
        (
            "def run():\n    try:\n        work()\n"
            "    except ValueError:\n        log()\n        raise\n"
        ),
    ],
)
def test_recovering_except_is_clean(tmp_path: Path, text: str) -> None:
    assert_clean(tmp_path, "clean.py", text)


def test_clean_repo_passes() -> None:
    assert check_recover_except.check_tree(ROOT) == []
