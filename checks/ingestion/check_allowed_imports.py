from __future__ import annotations

import ast
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "ingestion import is forbidden"

ALLOWED = {
    "main": frozenset({"run"}),
    "run": frozenset({"extract", "load", "transform", "manifest"}),
    "transform": frozenset({"load", "sources.source", "warehouse"}),
    "load": frozenset({"extract", "sources.source", "warehouse"}),
    "extract": frozenset({"sources.source"}),
    "sources": frozenset(),
    "manifest": frozenset({"sources.source", "sources.filesystem", "sources.rest"}),
    "warehouse": frozenset(),
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def module_name(path: Path, root: Path) -> str | None:
    try:
        resolved_path = path.resolve()
        ingestion_root = (root / "ingestion").resolve()
        relative = resolved_path.relative_to(ingestion_root)
    except ValueError:
        return None
    if path.suffix.lower() not in check_no_comments.PYTHON_SUFFIXES:
        return None
    suffix_path = relative.with_suffix("")
    parts = list(suffix_path.parts)
    if not parts or parts[0] == "tests":
        return None
    if parts[0] == "src":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts:
        return None
    return ".".join(parts)


def is_self(importer: str, imported: str) -> bool:
    return (
        importer == imported
        or importer.startswith(f"{imported}.")
        or imported.startswith(f"{importer}.")
    )


def is_ingestion(module: str) -> bool:
    return module.split(".", 1)[0] in ALLOWED


def resolve_from(current: str, module: str | None, level: int) -> str | None:
    if level == 0:
        return module
    package = current.split(".")[:-1]
    if level - 1 > len(package):
        return None
    base = package[: len(package) - (level - 1)]
    if module:
        return ".".join([*base, *module.split(".")])
    if not base:
        return None
    return ".".join(base)


def imported_modules(current: str, node: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(node, ast.Import):
        names = []
        for alias in node.names:
            names.append(alias.name)
        return names
    resolved = resolve_from(current, node.module, node.level)
    if resolved is None:
        return []
    return [resolved]


def is_allowed(importer: str, imported: str) -> bool:
    if is_self(importer, imported):
        return True
    default = frozenset()
    allowed = ALLOWED.get(importer, default)
    return imported in allowed


class AllowedImportVisitor(ast.NodeVisitor):
    def __init__(self, path: str, importer: str) -> None:
        self.path = path
        self.importer = importer
        self.findings: list[check_no_comments.Finding] = []

    def add(self, node: ast.Import | ast.ImportFrom) -> None:
        finding = check_no_comments.Finding(self.path, node.lineno, MESSAGE)
        self.findings.append(finding)

    def visit_Import(self, node: ast.Import) -> None:
        self.check(node)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.check(node)
        self.generic_visit(node)

    def check(self, node: ast.Import | ast.ImportFrom) -> None:
        for imported in imported_modules(self.importer, node):
            if is_ingestion(imported) and not is_allowed(self.importer, imported):
                self.add(node)
                return


def check_python(path: Path, root: Path, importer: str) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        text = path.read_text(encoding="utf-8")
        filename = str(path)
        tree = ast.parse(text, filename=filename)
    except (SyntaxError, UnicodeDecodeError) as err:
        return [check_no_comments.Finding(relative, 1, f"could not parse Python: {err}")]
    visitor = AllowedImportVisitor(relative, importer)
    visitor.visit(tree)
    return visitor.findings


def check_file(path: Path, root: Path) -> list[check_no_comments.Finding]:
    importer = module_name(path, root)
    if importer is None:
        return []
    return check_python(path, root, importer)


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    ingestion = root / "ingestion"
    if not ingestion.is_dir():
        return []
    findings: list[check_no_comments.Finding] = []
    for path in check_no_comments.iter_files(ingestion):
        resolved_path = path.resolve()
        resolved_ingestion = ingestion.resolve()
        relative = resolved_path.relative_to(resolved_ingestion)
        if relative.parts and relative.parts[0] == "tests":
            continue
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
