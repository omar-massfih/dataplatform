import sys
import traceback

import dlt


def main() -> None:
    dlt.pipeline(pipeline_name="ingest_runner")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
