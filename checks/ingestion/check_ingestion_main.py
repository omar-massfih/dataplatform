from __future__ import annotations

import sys
from pathlib import Path

import check_no_comments

MESSAGE = "only main.py is allowed at the top of ingestion"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def is_python(path: Path) -> bool:
    return path.suffix.lower() in check_no_comments.PYTHON_SUFFIXES


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    ingestion = root / "ingestion"
    if not ingestion.is_dir():
        return []
    findings: list[check_no_comments.Finding] = []
    main = ingestion / "main.py"
    if not main.is_file():
        findings.append(check_no_comments.Finding("ingestion/main.py", 1, MESSAGE))
    for path in sorted(ingestion.iterdir()):
        if not path.is_file():
            continue
        if not is_python(path):
            continue
        if path.name == "main.py":
            continue
        relative = check_no_comments.rel(path, root)
        findings.append(check_no_comments.Finding(relative, 1, MESSAGE))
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
    for finding in findings:
        print(finding.render())
    if findings:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
