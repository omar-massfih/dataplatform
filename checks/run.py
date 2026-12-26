from __future__ import annotations

import importlib
import sys
from pathlib import Path


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def check_dirs(root: Path) -> list[Path]:
    return [
        root / "checks" / "shared",
        root / "checks" / "ingestion",
        root / "checks" / "transformation",
        root / "checks" / "orchestration",
    ]


def add_paths(root: Path) -> None:
    for directory in check_dirs(root):
        path = str(directory)
        if path not in sys.path:
            sys.path.insert(0, path)


def check_files(directory: Path) -> list[Path]:
    files: list[Path] = []
    if not directory.is_dir():
        return files
    paths = directory.glob("check_*.py")
    for path in sorted(paths):
        files.append(path)
    return files


def run_check(path: Path, root: Path) -> int:
    module = importlib.import_module(path.stem)
    return module.main([str(root)])


def check_paths(root: Path) -> list[Path]:
    paths: list[Path] = []
    for directory in check_dirs(root):
        found = check_files(directory)
        paths.extend(found)
    return paths


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        args = sys.argv[1:]
    else:
        args = argv
    if args:
        root = Path(args[0]).resolve()
    else:
        root = repo_root()
    add_paths(root)
    failed = False
    for path in check_paths(root):
        if run_check(path, root) != 0:
            failed = True
    if failed:
        return 1
    return 0


if __name__ == "__main__":
    status = main()
    raise SystemExit(status)
