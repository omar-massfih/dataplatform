from __future__ import annotations

import ast
import sys
from pathlib import Path

import check_no_comments

MESSAGE = "ingest import is forbidden"

ALLOWED = {
    "ingest.ingest_runner.main": frozenset({"ingest.run", "ingest.manifest"}),
    "ingest.run": frozenset(
        {"ingest.extract", "ingest.load", "ingest.transform", "ingest.manifest"}
    ),
    "ingest.transform": frozenset({"ingest.load", "ingest.manifest", "ingest.warehouse"}),
    "ingest.load": frozenset({"ingest.extract", "ingest.manifest", "ingest.warehouse"}),
    "ingest.extract": frozenset({"ingest.bucket", "ingest.manifest", "ingest.raw"}),
    "ingest.raw.reader": frozenset({"ingest.bucket"}),
    "ingest.raw.writer": frozenset({"ingest.bucket"}),
    "ingest.manifest": frozenset(),
    "ingest.warehouse": frozenset(),
    "ingest.bucket": frozenset(),
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def module_name(path: Path, root: Path) -> str | None:
    try:
        relative = path.resolve().relative_to(root.resolve())
    except ValueError:
        return None
    if not relative.parts or relative.parts[0] != "ingest":
        return None
    if path.suffix.lower() not in check_no_comments.PYTHON_SUFFIXES:
        return None
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts:
        return None
    return ".".join(parts)


def imported_unit(module: str) -> str:
    if module == "ingest.raw" or module.startswith("ingest.raw."):
        return "ingest.raw"
    return module


def is_self(importer: str, imported: str) -> bool:
    return (
        importer == imported
        or importer.startswith(f"{imported}.")
        or imported.startswith(f"{importer}.")
    )


def is_ingest(module: str) -> bool:
    return module == "ingest" or module.startswith("ingest.")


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
        return [alias.name for alias in node.names]
    resolved = resolve_from(current, node.module, node.level)
    if resolved is None:
        return []
    if resolved == "ingest":
        names = []
        for alias in node.names:
            if alias.name == "*":
                names.append("ingest")
            else:
                names.append(f"ingest.{alias.name}")
        return names
    return [resolved]


def is_allowed(importer: str, imported: str) -> bool:
    unit = imported_unit(imported)
    if is_self(importer, unit):
        return True
    return unit in ALLOWED.get(importer, frozenset())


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
            if is_ingest(imported) and not is_allowed(self.importer, imported):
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
    ingest = root / "ingest"
    if not ingest.is_dir():
        return []
    findings: list[check_no_comments.Finding] = []
    for path in check_no_comments.iter_files(ingest):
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
