from __future__ import annotations

import re
import sys
from pathlib import Path

import check_no_comments
import yaml

MESSAGE = "bronze silver gold name is forbidden"
TIER_NAME = re.compile(r"(^|_)(bronze|silver|gold)(_|$)", re.IGNORECASE)


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def has_tier_name(value: str) -> bool:
    return TIER_NAME.search(value) is not None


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
        files.extend(sql_files(root / "transformation" / "models" / layer))
    return files


def check_sources(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return []
    if not isinstance(loaded, dict):
        return []
    sources = loaded.get("sources")
    if not isinstance(sources, list):
        return []
    findings: list[check_no_comments.Finding] = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        name = source.get("name")
        if isinstance(name, str) and has_tier_name(name):
            findings.append(check_no_comments.Finding(relative, 1, MESSAGE))
    return findings


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    for path in model_sql(root):
        if has_tier_name(path.stem):
            relative = check_no_comments.rel(path, root)
            findings.append(check_no_comments.Finding(relative, 1, MESSAGE))
    sources = root / "transformation" / "models" / "staging" / "sources.yml"
    if sources.is_file():
        findings.extend(check_sources(sources, root))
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
        print(item.render())
    if findings:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
