from datetime import datetime
from zoneinfo import ZoneInfo

import dlt

from ingest.manifest import Source
from ingest.raw.reader import RawFile, raw_files, read_raw_file
from ingest.warehouse import WarehouseError, read, write

LOAD_TIMESTAMP_COLUMN = "loaded_at"
_PIPELINE_SUFFIX = "_load"


class LoadError(Exception):
    pass


def load(source: Source) -> None:
    files = raw_files(source.name)
    if not files:
        raise LoadError(f"{source.name}: no raw files")

    loaded_at = datetime.now(ZoneInfo("Europe/Oslo"))

    try:
        write(f"{source.name}{_PIPELINE_SUFFIX}", source.name, _rows(files, loaded_at))
    except WarehouseError as err:
        raise LoadError(f"{source.name}: {err}") from err


def loaded_tables(source: Source) -> dict[str, list[dict]]:
    try:
        loaded = read(f"{source.name}{_PIPELINE_SUFFIX}", source.name)
    except WarehouseError as err:
        raise LoadError(f"{source.name}: {err}") from err

    for name, rows in loaded.items():
        if rows and LOAD_TIMESTAMP_COLUMN not in rows[0]:
            raise LoadError(f"{name}: expected {LOAD_TIMESTAMP_COLUMN}")

    return loaded


def _rows(files: list[RawFile], loaded_at: datetime) -> object:
    @dlt.resource(
        name="raw_files",
        primary_key="key",
        incremental=dlt.sources.incremental("modified_at"),
    )
    def raw_files() -> object:
        for raw_file in files:
            yield {
                "key": raw_file.key,
                "table": raw_file.table,
                "modified_at": raw_file.modified_at,
            }

    @dlt.transformer(data_from=raw_files, name="rows", write_disposition="append")
    def rows(item: dict) -> object:
        raw_file = read_raw_file(item["key"])

        for row in _stamp(raw_file.rows, loaded_at):
            yield dlt.mark.with_table_name(row, raw_file.table)

    return rows()


def _stamp(rows: list[dict], loaded_at: datetime) -> list[dict]:
    return [{**row, LOAD_TIMESTAMP_COLUMN: loaded_at} for row in rows]
