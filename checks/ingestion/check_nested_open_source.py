from __future__ import annotations

import ast
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "open_source(load_manifest(...)) is forbidden"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def is_load_manifest_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    return call_name(node.func) == "load_manifest"


class NestedOpenSourceVisitor(ast.NodeVisitor):
    def __init__(self, path: str) -> None:
        self.path = path
        self.findings: list[check_no_comments.Finding] = []

    def visit_Call(self, node: ast.Call) -> None:
        if call_name(node.func) == "open_source" and self.nests_load_manifest(node):
            self.findings.append(check_no_comments.Finding(self.path, node.lineno, MESSAGE))
        self.generic_visit(node)

    def nests_load_manifest(self, node: ast.Call) -> bool:
        for arg in node.args:
            if is_load_manifest_call(arg):
                return True
        for keyword in node.keywords:
            if is_load_manifest_call(keyword.value):
                return True
        return False


def check_python(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError) as err:
        return [check_no_comments.Finding(relative, 1, f"could not parse Python: {err}")]
    visitor = NestedOpenSourceVisitor(relative)
    visitor.visit(tree)
    return visitor.findings


def check_file(path: Path, root: Path) -> list[check_no_comments.Finding]:
    if path.suffix.lower() not in check_no_comments.PYTHON_SUFFIXES:
        return []
    return check_python(path, root)


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    for path in check_no_comments.iter_files(root):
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
