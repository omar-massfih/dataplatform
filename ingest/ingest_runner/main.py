import sys
import traceback

from ingest.extract import run as extract
from ingest.landing.run import run as land
from ingest.manifest import ManifestError, load


def main() -> None:
    args = sys.argv[1:]
    if not args:
        raise ManifestError("expected a manifest path")

    for path in args:
        source = load(path)
        land(source)
        extract(source)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
