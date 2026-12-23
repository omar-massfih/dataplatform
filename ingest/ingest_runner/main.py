import sys
import traceback

from ingest.manifest import ManifestError
from ingest.run import run


def main() -> None:
    args = sys.argv[1:]
    if not args:
        raise ManifestError("expected a manifest path")

    for path in args:
        run(path)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
