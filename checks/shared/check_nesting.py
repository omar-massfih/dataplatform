from __future__ import annotations

import ast
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "nesting is too deep"
MAX_DEPTH = 2
COMPOUND = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.Try,
)


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


class NestingVisitor(ast.NodeVisitor):
    def __init__(self, path: str) -> None:
        self.path = path
        self.depth = 0
        self.findings: list[check_no_comments.Finding] = []

    def visit_compound(self, node: ast.stmt) -> None:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            finding = check_no_comments.Finding(self.path, node.lineno, MESSAGE)
            self.findings.append(finding)
        self.generic_visit(node)
        self.depth -= 1

    def visit_If(self, node: ast.If) -> None:
        self.visit_compound(node)

    def visit_For(self, node: ast.For) -> None:
        self.visit_compound(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self.visit_compound(node)

    def visit_While(self, node: ast.While) -> None:
        self.visit_compound(node)

    def visit_With(self, node: ast.With) -> None:
        self.visit_compound(node)

    def visit_AsyncWith(self, node: ast.AsyncWith) -> None:
        self.visit_compound(node)

    def visit_Try(self, node: ast.Try) -> None:
        self.visit_compound(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.visit_scope(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.visit_scope(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.visit_scope(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self.visit_scope(node)

    def visit_scope(self, node: ast.AST) -> None:
        saved = self.depth
        self.depth = 0
        self.generic_visit(node)
        self.depth = saved


def check_python(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        text = path.read_text(encoding="utf-8")
        filename = str(path)
        tree = ast.parse(text, filename=filename)
    except (SyntaxError, UnicodeDecodeError) as err:
        message = f"could not parse Python: {err}"
        finding = check_no_comments.Finding(relative, 1, message)
        return [finding]
    visitor = NestingVisitor(relative)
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
