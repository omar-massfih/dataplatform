from __future__ import annotations

import ast
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "nested call is forbidden"
BUILTIN_CLASSES = {
    "BaseException",
    "Exception",
    "bool",
    "bytearray",
    "bytes",
    "classmethod",
    "complex",
    "dict",
    "enumerate",
    "filter",
    "float",
    "frozenset",
    "int",
    "list",
    "map",
    "memoryview",
    "object",
    "property",
    "range",
    "reversed",
    "set",
    "slice",
    "staticmethod",
    "str",
    "super",
    "tuple",
    "type",
    "zip",
}
LOWERCASE_CLASSES = {
    "incremental",
    "postgres",
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def is_class_name(name: str) -> bool:
    if not name:
        return False
    if name in BUILTIN_CLASSES or name in LOWERCASE_CLASSES:
        return True
    if name.endswith("Error"):
        return True
    return name[0].isupper()


def is_class_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    name = call_name(node.func)
    if name is None:
        return False
    return is_class_name(name)


def nested_call(node: ast.AST) -> ast.Call | None:
    if isinstance(node, ast.Call):
        return node
    if isinstance(node, ast.Starred) and isinstance(node.value, ast.Call):
        return node.value
    return None


def is_forbidden_nested(node: ast.AST) -> bool:
    call = nested_call(node)
    if call is None:
        return False
    return not is_class_call(call)


class NestedCallVisitor(ast.NodeVisitor):
    def __init__(self, path: str) -> None:
        self.path = path
        self.findings: list[check_no_comments.Finding] = []

    def visit_Call(self, node: ast.Call) -> None:
        if self.nests_call(node):
            finding = check_no_comments.Finding(self.path, node.lineno, MESSAGE)
            self.findings.append(finding)
        self.generic_visit(node)

    def nests_call(self, node: ast.Call) -> bool:
        if isinstance(node.func, ast.Call) and is_forbidden_nested(node.func):
            return True
        for arg in node.args:
            if is_forbidden_nested(arg):
                return True
        for keyword in node.keywords:
            if is_forbidden_nested(keyword.value):
                return True
        return False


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
    visitor = NestedCallVisitor(relative)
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
