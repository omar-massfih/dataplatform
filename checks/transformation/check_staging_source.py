from __future__ import annotations

import re
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "staging must read one transform source"
SOURCE_CALL = re.compile(
    r"""source\(\s*['"]([^'"]+)['"]\s*,\s*['"]([^'"]+)['"]\s*\)""",
    re.IGNORECASE,
)


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def staging_sql(root: Path) -> list[Path]:
    directory = root / "transformation" / "models" / "staging"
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


def source_calls(text: str) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []
    for match in SOURCE_CALL.finditer(text):
        source_name = match.group(1)
        table_name = match.group(2)
        calls.append((source_name, table_name))
    return calls


def check_file(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as err:
        return [check_no_comments.Finding(relative, 1, f"could not read SQL: {err}")]
    sources = source_calls(text)
    if len(sources) == 1 and sources[0][0].endswith("_transform"):
        return []
    line = line_of(text, SOURCE_CALL)
    finding = check_no_comments.Finding(relative, line, MESSAGE)
    return [finding]


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    for path in staging_sql(root):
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
