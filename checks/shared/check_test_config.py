from __future__ import annotations

import ast
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "tests must not depend on config"
YAML_SUFFIXES = {".yaml", ".yml"}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def is_config_ref(value: str) -> bool:
    if "source_config" in value:
        return True
    path = Path(value)
    return path.suffix.lower() in YAML_SUFFIXES and len(path.parts) > 1


class ConfigRefVisitor(ast.NodeVisitor):
    def __init__(self, path: str) -> None:
        self.path = path
        self.findings: list[check_no_comments.Finding] = []

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and is_config_ref(node.value):
            self.findings.append(check_no_comments.Finding(self.path, node.lineno, MESSAGE))
        self.generic_visit(node)


def check_python(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError) as err:
        return [check_no_comments.Finding(relative, 1, f"could not parse Python: {err}")]
    visitor = ConfigRefVisitor(relative)
    visitor.visit(tree)
    return visitor.findings


def is_tests_path(relative: Path) -> bool:
    if not relative.parts:
        return False
    if len(relative.parts) >= 2 and relative.parts[0] == "checks" and relative.parts[1] == "tests":
        return True
    return (
        len(relative.parts) >= 2
        and relative.parts[0] in {"ingestion", "transformation"}
        and relative.parts[1] == "tests"
    )


def test_dirs(root: Path) -> list[Path]:
    return [
        root / "checks" / "tests",
        root / "ingestion" / "tests",
        root / "transformation" / "tests",
    ]


def check_file(path: Path, root: Path) -> list[check_no_comments.Finding]:
    if path.suffix.lower() not in check_no_comments.PYTHON_SUFFIXES:
        return []
    relative = Path(check_no_comments.rel(path, root))
    if not is_tests_path(relative):
        return []
    if path.name == "test_check_test_config.py":
        return []
    return check_python(path, root)


def test_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for tests in test_dirs(root):
        if tests.is_dir():
            files.extend(check_no_comments.iter_files(tests))
    return files


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    for path in test_files(root):
        findings.extend(check_file(path, root))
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
