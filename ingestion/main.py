import sys
import traceback

from ingestion.run import run


def main() -> None:
    args = sys.argv[1:]
    if not args:
        raise SystemExit("expected a manifest path")

    for path in args:
        run(path)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
