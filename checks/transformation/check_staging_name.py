from __future__ import annotations

import re
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "staging model name is forbidden"
STAGING_NAME = re.compile(r"^stg_[a-z0-9]+__[a-z0-9_]+$")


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


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    for path in staging_sql(root):
        if STAGING_NAME.fullmatch(path.stem) is None:
            relative = check_no_comments.rel(path, root)
            finding = check_no_comments.Finding(relative, 1, MESSAGE)
            findings.append(finding)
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
