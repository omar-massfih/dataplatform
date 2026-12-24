from __future__ import annotations

import sys
from pathlib import Path

import check_no_comments

MESSAGE = "empty __init__.py is forbidden"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def check_file(path: Path, root: Path) -> list[check_no_comments.Finding]:
    if path.name != "__init__.py":
        return []
    relative = check_no_comments.rel(path, root)
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as err:
        return [check_no_comments.Finding(relative, 1, f"could not read Python: {err}")]
    if text.strip() == "":
        return [check_no_comments.Finding(relative, 1, MESSAGE)]
    return []


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    for path in check_no_comments.iter_files(root):
        findings.extend(check_file(path, root))
    return findings


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]).resolve() if args else repo_root()
    findings = check_tree(root)
    for finding in findings:
        print(finding.render())
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
