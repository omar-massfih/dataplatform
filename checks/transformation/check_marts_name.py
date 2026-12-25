from __future__ import annotations

import re
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "marts model name is forbidden"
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


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    for path in marts_sql(root):
        is_dim = DIM_NAME.fullmatch(path.stem) is not None
        is_fact = FACT_NAME.fullmatch(path.stem) is not None
        if not is_dim and not is_fact:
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
