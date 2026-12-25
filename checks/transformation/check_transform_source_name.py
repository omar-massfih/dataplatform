from __future__ import annotations

import sys
from pathlib import Path

import check_no_comments
import yaml

MESSAGE = "transform source name is forbidden"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    transformation = root / "transformation"
    if not transformation.is_dir():
        return []
    path = transformation / "models" / "staging" / "sources.yml"
    relative = "transformation/models/staging/sources.yml"
    if not path.is_file():
        return [check_no_comments.Finding(relative, 1, MESSAGE)]
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as err:
        return [check_no_comments.Finding(relative, 1, f"could not read sources: {err}")]
    if not isinstance(loaded, dict):
        return [check_no_comments.Finding(relative, 1, MESSAGE)]
    sources = loaded.get("sources")
    if not isinstance(sources, list) or not sources:
        return [check_no_comments.Finding(relative, 1, MESSAGE)]
    findings: list[check_no_comments.Finding] = []
    for source in sources:
        if not isinstance(source, dict):
            findings.append(check_no_comments.Finding(relative, 1, MESSAGE))
            continue
        name = source.get("name")
        schema = source.get("schema")
        if not isinstance(name, str) or not name.endswith("_transform"):
            findings.append(check_no_comments.Finding(relative, 1, MESSAGE))
        if not isinstance(schema, str) or schema != name:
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
    for item in findings:
        print(item.render())
    if findings:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
