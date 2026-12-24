from __future__ import annotations

import ast
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "ingestion import is forbidden"

ALLOWED = {
    "ingestion.main": frozenset({"ingestion.run"}),
    "ingestion.run": frozenset(
        {"ingestion.extract", "ingestion.load", "ingestion.transform", "ingestion.manifest"}
    ),
    "ingestion.transform": frozenset(
        {"ingestion.load", "ingestion.manifest", "ingestion.warehouse"}
    ),
    "ingestion.load": frozenset({"ingestion.extract", "ingestion.manifest", "ingestion.warehouse"}),
    "ingestion.extract": frozenset({"ingestion.bucket", "ingestion.manifest", "ingestion.raw"}),
    "ingestion.raw": frozenset({"ingestion.bucket"}),
    "ingestion.manifest": frozenset(),
    "ingestion.warehouse": frozenset(),
    "ingestion.bucket": frozenset(),
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def module_name(path: Path, root: Path) -> str | None:
    try:
        relative = path.resolve().relative_to(root.resolve())
    except ValueError:
        return None
    if not relative.parts or relative.parts[0] != "ingestion":
        return None
    if path.suffix.lower() not in check_no_comments.PYTHON_SUFFIXES:
        return None
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "__init__":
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
    return module == "ingestion" or module.startswith("ingestion.")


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
    if resolved == "ingestion":
        names = []
        for alias in node.names:
            if alias.name == "*":
                names.append("ingestion")
            else:
                names.append(f"ingestion.{alias.name}")
        return names
    return [resolved]


def is_allowed(importer: str, imported: str) -> bool:
    if is_self(importer, imported):
        return True
    return imported in ALLOWED.get(importer, frozenset())


class AllowedImportVisitor(ast.NodeVisitor):
    def __init__(self, path: str, importer: str) -> None:
        self.path = path
        self.importer = importer
        self.findings: list[check_no_comments.Finding] = []

    def add(self, node: ast.Import | ast.ImportFrom) -> None:
        self.findings.append(check_no_comments.Finding(self.path, node.lineno, MESSAGE))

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
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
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
        relative = path.resolve().relative_to(ingestion.resolve())
        if relative.parts and relative.parts[0] == "tests":
            continue
        findings.extend(check_file(path, root))
    return findings


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]).resolve() if args else repo_root()
    findings = check_tree(root)
    for finding in findings:
        print(finding.render())
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
