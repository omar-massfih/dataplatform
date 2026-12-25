from __future__ import annotations

import ast
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "Any is forbidden"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


class AnyVisitor(ast.NodeVisitor):
    def __init__(self, path: str) -> None:
        self.path = path
        self.findings: list[check_no_comments.Finding] = []

    def add(self, node: ast.stmt | ast.expr) -> None:
        finding = check_no_comments.Finding(self.path, node.lineno, MESSAGE)
        self.findings.append(finding)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            if alias.name == "Any":
                self.add(node)
                break
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id == "Any":
            self.add(node)
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr == "Any":
            self.add(node)
        self.generic_visit(node)


def check_python(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        text = path.read_text(encoding="utf-8")
        filename = str(path)
        tree = ast.parse(text, filename=filename)
    except (SyntaxError, UnicodeDecodeError) as err:
        return [check_no_comments.Finding(relative, 1, f"could not parse Python: {err}")]
    visitor = AnyVisitor(relative)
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
