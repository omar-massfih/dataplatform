from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import ModuleType

import check_no_comments

MESSAGE = "generated dag is stale"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_generate(root: Path) -> ModuleType:
    orchestration = root / "orchestration"
    path = str(orchestration)
    if path not in sys.path:
        sys.path.insert(0, path)
    return importlib.import_module("generate")


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    orchestration = root / "orchestration"
    if not orchestration.is_dir():
        return []
    generate = load_generate(root)
    config_dir = orchestration / "config"
    template_dir = orchestration / "templates"
    output_dir = orchestration / "dags"
    rendered = generate.rendered_dags(config_dir, template_dir)
    findings: list[check_no_comments.Finding] = []
    expected = set(rendered)
    present = set()
    if output_dir.is_dir():
        paths = output_dir.glob("*.py")
        for path in paths:
            present.add(path.name)
    missing = expected - present
    extra = present - expected
    missing_names = sorted(missing)
    extra_names = sorted(extra)
    for name in missing_names:
        relative = f"orchestration/dags/{name}"
        finding = check_no_comments.Finding(relative, 1, MESSAGE)
        findings.append(finding)
    for name in extra_names:
        relative = f"orchestration/dags/{name}"
        finding = check_no_comments.Finding(relative, 1, MESSAGE)
        findings.append(finding)
    for name, text in rendered.items():
        path = output_dir / name
        if not path.is_file():
            continue
        current = path.read_text(encoding="utf-8")
        if current == text:
            continue
        relative = f"orchestration/dags/{name}"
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
