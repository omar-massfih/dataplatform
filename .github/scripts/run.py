from __future__ import annotations

import importlib
import sys
from pathlib import Path


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def check_dirs(root: Path) -> list[Path]:
    return [
        root / ".github" / "scripts" / "shared",
        root / ".github" / "scripts" / "ingestion",
        root / ".github" / "scripts" / "transformation",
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
    for path in sorted(directory.glob("check_*.py")):
        files.append(path)
    return files


def run_check(path: Path, root: Path) -> int:
    module = importlib.import_module(path.stem)
    return module.main([str(root)])


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]).resolve() if args else repo_root()
    add_paths(root)
    failed = False
    for directory in check_dirs(root):
        for path in check_files(directory):
            if run_check(path, root) != 0:
                failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
