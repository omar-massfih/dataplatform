from datetime import datetime
from zoneinfo import ZoneInfo

import dlt
from dlt.sources import DltResource
from dlt.sources.filesystem import FileItem
from pydantic import BaseModel, ConfigDict

from extract import incremental_extracted_files, list_extracted_files, read_extracted_rows
from sources.source import Source
from warehouse import read_dataset, write_dataset

_LOAD_TIMESTAMP_COLUMN = "loaded_at"
_PIPELINE_SUFFIX = "_load"


class LoadedRow(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True)

    loaded_at: datetime
    values: dict


def load(source: Source) -> None:
    items = list_extracted_files(source.name)
    if not items:
        return

    loaded_at = datetime.now(ZoneInfo("Europe/Oslo"))
    rows = _rows(source.name, loaded_at)
    write_dataset(
        f"{source.name}{_PIPELINE_SUFFIX}",
        source.name,
        rows,
    )


def loaded_tables(source: Source) -> dict[str, list[LoadedRow]]:
    tables = read_dataset(f"{source.name}{_PIPELINE_SUFFIX}", source.name)
    loaded: dict[str, list[LoadedRow]] = {}
    for name, rows in tables.items():
        loaded[name] = _loaded_rows(rows)
    return loaded


def _loaded_rows(rows: list[dict]) -> list[LoadedRow]:
    records = []
    for row in rows:
        loaded_at = row.pop(_LOAD_TIMESTAMP_COLUMN)
        record = LoadedRow(loaded_at=loaded_at, values=row)
        records.append(record)
    return records


def _rows(source: str, loaded_at: datetime) -> DltResource:
    files = incremental_extracted_files(source)

    @dlt.transformer(
        data_from=files,
        name="rows",
        write_disposition="append",
        max_table_nesting=0,
    )
    def rows(item: FileItem) -> object:
        for row in read_extracted_rows(item):
            row.data[_LOAD_TIMESTAMP_COLUMN] = loaded_at
            yield row

    return rows()
