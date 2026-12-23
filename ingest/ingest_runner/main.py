import sys
import traceback

from ingest.landing.run import run
from ingest.manifest import ManifestError, load


def main() -> None:
    args = sys.argv[1:]
    if not args:
        raise ManifestError("expected a manifest path")

    for path in args:
        run(load(path))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
