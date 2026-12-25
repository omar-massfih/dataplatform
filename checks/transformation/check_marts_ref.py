from __future__ import annotations

import re
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "marts must read staging or marts"
REF_CALL = re.compile(r"""ref\(\s*['"]([^'"]+)['"]\s*\)""", re.IGNORECASE)
STAGING_NAME = re.compile(r"^stg_[a-z0-9]+__[a-z0-9_]+$")
DIM_NAME = re.compile(r"^dim_[a-z0-9_]+$")
FACT_NAME = re.compile(r"^fct_[a-z0-9_]+$")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def marts_sql(root: Path) -> list[Path]:
    directory = root / "transformation" / "models" / "marts"
    files: list[Path] = []
    if not directory.is_dir():
        return files
    for path in check_no_comments.iter_files(directory):
        if path.suffix.lower() == ".sql":
            files.append(path)
    return files


def line_of(text: str, pattern: re.Pattern[str]) -> int:
    lines = text.splitlines()
    for line_no, line in enumerate(lines, start=1):
        if pattern.search(line):
            return line_no
    return 1


def ref_calls(text: str) -> list[str]:
    calls: list[str] = []
    for match in REF_CALL.finditer(text):
        name = match.group(1)
        calls.append(name)
    return calls


def is_marts_ref(name: str) -> bool:
    return (
        STAGING_NAME.fullmatch(name) is not None
        or DIM_NAME.fullmatch(name) is not None
        or FACT_NAME.fullmatch(name) is not None
    )


def check_file(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as err:
        return [check_no_comments.Finding(relative, 1, f"could not read SQL: {err}")]
    refs = ref_calls(text)
    if not refs:
        return [check_no_comments.Finding(relative, 1, MESSAGE)]
    for name in refs:
        if not is_marts_ref(name):
            line = line_of(text, REF_CALL)
            finding = check_no_comments.Finding(relative, line, MESSAGE)
            return [finding]
    return []


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    for path in marts_sql(root):
        found = check_file(path, root)
        findings.extend(found)
    return findings


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        args = sys.argv[1:]
    else:
        args = argv
    if args:
        root = Path(args[0]).resolve()
    else:
        root = repo_root()
    findings = check_tree(root)
    for item in findings:
        line = item.render()
        print(line)
    if findings:
        return 1
    return 0


if __name__ == "__main__":
    status = main()
    raise SystemExit(status)
