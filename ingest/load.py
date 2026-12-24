from datetime import datetime
from zoneinfo import ZoneInfo

import dlt

from ingest.extract import ExtractedFile, ExtractError, extracted_files, read_extracted_file
from ingest.manifest import Source
from ingest.warehouse import WarehouseError, read_dataset, write_dataset

LOAD_TIMESTAMP_COLUMN = "loaded_at"
_PIPELINE_SUFFIX = "_load"


class LoadError(Exception):
    pass


def load(source: Source) -> None:
    try:
        files = extracted_files(source)
        if not files:
            raise LoadError(f"{source.name}: no extracted files")

        loaded_at = datetime.now(ZoneInfo("Europe/Oslo"))
        write_dataset(f"{source.name}{_PIPELINE_SUFFIX}", source.name, _rows(files, loaded_at))
    except ExtractError as err:
        raise LoadError(f"{source.name}: {err}") from err
    except WarehouseError as err:
        raise LoadError(f"{source.name}: {err}") from err


def loaded_tables(source: Source) -> dict[str, list[dict]]:
    try:
        loaded = read_dataset(f"{source.name}{_PIPELINE_SUFFIX}", source.name)
    except WarehouseError as err:
        raise LoadError(f"{source.name}: {err}") from err

    for name, rows in loaded.items():
        if rows and LOAD_TIMESTAMP_COLUMN not in rows[0]:
            raise LoadError(f"{name}: expected {LOAD_TIMESTAMP_COLUMN}")

    return loaded


def _rows(files: list[ExtractedFile], loaded_at: datetime) -> object:
    @dlt.resource(
        name="extracted_files",
        primary_key="key",
        incremental=dlt.sources.incremental("modified_at"),
    )
    def extracted_files() -> object:
        for extracted_file in files:
            yield {
                "key": extracted_file.key,
                "table": extracted_file.table,
                "modified_at": extracted_file.modified_at,
            }

    @dlt.transformer(data_from=extracted_files, name="rows", write_disposition="append")
    def rows(item: dict) -> object:
        extracted_file = read_extracted_file(item["key"])

        for row in _stamp(extracted_file.rows, loaded_at):
            yield dlt.mark.with_table_name(row, extracted_file.table)

    return rows()


def _stamp(rows: list[dict], loaded_at: datetime) -> list[dict]:
    return [{**row, LOAD_TIMESTAMP_COLUMN: loaded_at} for row in rows]
