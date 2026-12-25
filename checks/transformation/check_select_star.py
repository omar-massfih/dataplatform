from __future__ import annotations

import re
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "select star is forbidden"
COUNT_STAR = re.compile(r"\bcount\s*\(\s*\*\s*\)", re.IGNORECASE)
STAR = re.compile(r"\*")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def sql_files(directory: Path) -> list[Path]:
    files: list[Path] = []
    if not directory.is_dir():
        return files
    for path in check_no_comments.iter_files(directory):
        if path.suffix.lower() == ".sql":
            files.append(path)
    return files


def model_sql(root: Path) -> list[Path]:
    files: list[Path] = []
    for layer in ("staging", "marts"):
        found = sql_files(root / "transformation" / "models" / layer)
        files.extend(found)
    return files


def without_count_star(text: str) -> str:
    return COUNT_STAR.sub("", text)


def star_line(text: str) -> int:
    lines = text.splitlines()
    for line_no, line in enumerate(lines, start=1):
        cleaned = without_count_star(line)
        if STAR.search(cleaned):
            return line_no
    return 1


def check_file(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as err:
        return [check_no_comments.Finding(relative, 1, f"could not read SQL: {err}")]
    cleaned = without_count_star(text)
    if STAR.search(cleaned) is None:
        return []
    line = star_line(text)
    finding = check_no_comments.Finding(relative, line, MESSAGE)
    return [finding]


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    for path in model_sql(root):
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
