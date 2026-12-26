from __future__ import annotations

import ast
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "private import is forbidden"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def is_dunder(name: str) -> bool:
    return len(name) > 4 and name.startswith("__") and name.endswith("__")


def is_private(name: str) -> bool:
    return name.startswith("_") and not is_dunder(name)


def module_is_private(module: str | None) -> bool:
    if not module:
        return False
    return any(is_private(part) for part in module.split("."))


class PrivateImportVisitor(ast.NodeVisitor):
    def __init__(self, path: str) -> None:
        self.path = path
        self.findings: list[check_no_comments.Finding] = []

    def add(self, node: ast.Import | ast.ImportFrom) -> None:
        finding = check_no_comments.Finding(self.path, node.lineno, MESSAGE)
        self.findings.append(finding)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if module_is_private(alias.name):
                self.add(node)
                break
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if module_is_private(node.module):
            self.add(node)
            self.generic_visit(node)
            return
        for alias in node.names:
            if alias.name != "*" and is_private(alias.name):
                self.add(node)
                break
        self.generic_visit(node)


def check_python(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        text = path.read_text(encoding="utf-8")
        filename = str(path)
        tree = ast.parse(text, filename=filename)
    except (SyntaxError, UnicodeDecodeError) as err:
        return [check_no_comments.Finding(relative, 1, f"could not parse Python: {err}")]
    visitor = PrivateImportVisitor(relative)
    visitor.visit(tree)
    return visitor.findings


def check_file(path: Path, root: Path) -> list[check_no_comments.Finding]:
    if path.suffix.lower() not in check_no_comments.PYTHON_SUFFIXES:
        return []
    return check_python(path, root)


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    for path in check_no_comments.iter_files(root):
        found = check_file(path, root)
        findings.extend(found)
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
        line = finding.render()
        print(line)
    if findings:
        return 1
    return 0


if __name__ == "__main__":
    status = main()
    raise SystemExit(status)
