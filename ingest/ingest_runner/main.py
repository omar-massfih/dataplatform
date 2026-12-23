import sys
import traceback

from ingest.manifest import ManifestError, load


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        raise ManifestError("expected a manifest path")
    for path in args:
        load(path)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
