from datetime import datetime
from zoneinfo import ZoneInfo

import dlt

from ingest.landing.reader import LandedFile, landed_files, read_file
from ingest.manifest import Source
from ingest.warehouse import WarehouseError, read, write

EXTRACT_TIMESTAMP_COLUMN = "extracted_at"
_PIPELINE_SUFFIX = "_extract"


class ExtractError(Exception):
    pass


def extract(source: Source) -> None:
    files = landed_files(source.name)
    if not files:
        raise ExtractError(f"{source.name}: no landed files")

    extracted_at = datetime.now(ZoneInfo("Europe/Oslo"))

    try:
        write(f"{source.name}{_PIPELINE_SUFFIX}", source.name, _rows(files, extracted_at))
    except WarehouseError as err:
        raise ExtractError(f"{source.name}: {err}") from err


def extracted_tables(source: Source) -> dict[str, list[dict]]:
    try:
        extracted = read(f"{source.name}{_PIPELINE_SUFFIX}", source.name)
    except WarehouseError as err:
        raise ExtractError(f"{source.name}: {err}") from err

    for name, rows in extracted.items():
        if rows and EXTRACT_TIMESTAMP_COLUMN not in rows[0]:
            raise ExtractError(f"{name}: expected {EXTRACT_TIMESTAMP_COLUMN}")

    return extracted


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
    return [{**row, EXTRACT_TIMESTAMP_COLUMN: extracted_at} for row in rows]
