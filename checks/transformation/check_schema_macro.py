from __future__ import annotations

import sys
from pathlib import Path

import check_no_comments

MESSAGE = "literal schema macro is missing"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    transformation = root / "transformation"
    if not transformation.is_dir():
        return []
    path = transformation / "macros" / "generate_schema_name.sql"
    if path.is_file():
        return []
    relative = "transformation/macros/generate_schema_name.sql"
    return [check_no_comments.Finding(relative, 1, MESSAGE)]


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
