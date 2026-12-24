from __future__ import annotations

import sys
from pathlib import Path

import check_no_comments

MESSAGE = "transformation model path is forbidden"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    models = root / "transformation" / "models"
    if not models.is_dir():
        return []
    findings: list[check_no_comments.Finding] = []
    for path in check_no_comments.iter_files(models):
        relative = check_no_comments.rel(path, root)
        parts = Path(relative).parts
        if path.suffix.lower() == ".sql":
            if len(parts) == 4 and parts[2] in {"staging", "marts"}:
                continue
            findings.append(check_no_comments.Finding(relative, 1, MESSAGE))
            continue
        if relative == "transformation/models/staging/sources.yml":
            continue
        findings.append(check_no_comments.Finding(relative, 1, MESSAGE))
    return findings


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]).resolve() if args else repo_root()
    findings = check_tree(root)
    for item in findings:
        print(item.render())
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
