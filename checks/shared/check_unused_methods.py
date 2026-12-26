from __future__ import annotations

import ast
import sys
from pathlib import Path

import check_no_comments

FUNCTION_MESSAGE = "unused function is forbidden"
METHOD_MESSAGE = "unused method is forbidden"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def is_dunder(name: str) -> bool:
    return len(name) > 4 and name.startswith("__") and name.endswith("__")


def decorator_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Call):
        return decorator_name(node.func)
    return None


def is_fixture(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(decorator_name(decorator) == "fixture" for decorator in node.decorator_list)


def is_validator(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for decorator in node.decorator_list:
        name = decorator_name(decorator)
        if name in {"field_validator", "model_validator"}:
            return True
    return False


def is_ignored(name: str, method: bool, fixture: bool) -> bool:
    if fixture or name.startswith("test_") or is_dunder(name):
        return True
    if method and (name.startswith("visit_") or name.startswith("do_") or name == "log_message"):
        return True
    return False


class Definition:
    def __init__(self, path: str, line: int, name: str, method: bool) -> None:
        self.path = path
        self.line = line
        self.name = name
        self.method = method


class DefinitionVisitor(ast.NodeVisitor):
    def __init__(self, path: str) -> None:
        self.path = path
        self.definitions: list[Definition] = []
        self.class_depth = 0

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.class_depth += 1
        self.generic_visit(node)
        self.class_depth -= 1

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.add(node)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.add(node)
        self.generic_visit(node)

    def add(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        method = self.class_depth > 0
        fixture = is_fixture(node)
        if is_validator(node) or is_ignored(node.name, method, fixture):
            return
        definition = Definition(self.path, node.lineno, node.name, method)
        self.definitions.append(definition)


class UseVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.names: set[str] = set()

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self.names.add(node.id)
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.ctx, ast.Load):
            self.names.add(node.attr)
        self.generic_visit(node)


def parse_python(path: Path, root: Path) -> ast.AST | check_no_comments.Finding:
    relative = check_no_comments.rel(path, root)
    try:
        text = path.read_text(encoding="utf-8")
        filename = str(path)
        return ast.parse(text, filename=filename)
    except (SyntaxError, UnicodeDecodeError) as err:
        return check_no_comments.Finding(relative, 1, f"could not parse Python: {err}")


def python_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in check_no_comments.iter_files(root):
        if path.suffix.lower() in check_no_comments.PYTHON_SUFFIXES:
            files.append(path)
    return files


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    findings: list[check_no_comments.Finding] = []
    definitions: list[Definition] = []
    uses: set[str] = set()

    for path in python_files(root):
        parsed = parse_python(path, root)
        if isinstance(parsed, check_no_comments.Finding):
            findings.append(parsed)
            continue

        relative = check_no_comments.rel(path, root)
        definition_visitor = DefinitionVisitor(relative)
        definition_visitor.visit(parsed)
        definitions.extend(definition_visitor.definitions)

        use_visitor = UseVisitor()
        use_visitor.visit(parsed)
        uses.update(use_visitor.names)

    for definition in definitions:
        if definition.name in uses:
            continue
        if definition.method:
            message = METHOD_MESSAGE
        else:
            message = FUNCTION_MESSAGE
        finding = check_no_comments.Finding(definition.path, definition.line, message)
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
    for finding in findings:
        line = finding.render()
        print(line)
    if findings:
        return 1
    return 0


if __name__ == "__main__":
    status = main()
    raise SystemExit(status)
