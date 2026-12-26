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
        layers = {"staging", "marts", "reporting"}
        if path.suffix.lower() == ".sql" and len(parts) == 4 and parts[2] in layers:
            continue
        if path.suffix.lower() == ".sql":
            finding = check_no_comments.Finding(relative, 1, MESSAGE)
            findings.append(finding)
            continue
        if relative == "transformation/models/staging/sources.yml":
            continue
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
