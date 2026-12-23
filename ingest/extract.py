import os
from datetime import datetime
from zoneinfo import ZoneInfo

import dlt
from dlt.common.exceptions import DltException
from dlt.destinations import postgres

from ingest.landing.reader import LandedFile, landed_files, read_file
from ingest.manifest import Source

_CREDENTIALS = "DESTINATION__POSTGRES__CREDENTIALS"


class ExtractError(Exception):
    pass


def run(source: Source) -> None:
    credentials = os.environ.get(_CREDENTIALS, "").strip()
    if not credentials:
        raise ExtractError(f"expected {_CREDENTIALS}")

    files = landed_files(source.name)
    if not files:
        raise ExtractError(f"{source.name}: no landed files")

    pipeline = dlt.pipeline(
        pipeline_name=f"{source.name}_extract",
        destination=postgres(credentials),
        dataset_name=source.name,
    )
    try:
        pipeline.sync_destination()
        extracted_at = datetime.now(ZoneInfo("Europe/Oslo"))
        pipeline.run(_rows(files, extracted_at))
    except DltException as err:
        raise ExtractError(f"{source.name}: {err}") from err


def _rows(files: list[LandedFile], extracted_at: datetime) -> object:
    @dlt.resource(
        name="landed_files",
        primary_key="key",
        incremental=dlt.sources.incremental("modified_at"),
    )
    def landed_files() -> object:
        for landed_file in files:
            yield {
                "key": landed_file.key,
                "table": landed_file.table,
                "modified_at": landed_file.modified_at,
            }

    @dlt.transformer(data_from=landed_files, name="rows", write_disposition="append")
    def rows(item: dict) -> object:
        landed_file = read_file(item["key"])

        for row in _stamp(landed_file.rows, extracted_at):
            yield dlt.mark.with_table_name(row, landed_file.table)

    return rows()


def _stamp(rows: list[dict], extracted_at: datetime) -> list[dict]:
    return [{**row, "extracted_at": extracted_at} for row in rows]
