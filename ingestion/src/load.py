from datetime import datetime
from zoneinfo import ZoneInfo

import dlt
from dlt.sources import DltResource

from extract import extracted_files, extracted_items, read_extracted_item
from sources.source import Source
from warehouse import read_dataset, write_dataset

LOAD_TIMESTAMP_COLUMN = "loaded_at"
_PIPELINE_SUFFIX = "_load"


def load(source: Source) -> None:
    items = extracted_items(source.name)
    if not items:
        return

    loaded_at = datetime.now(ZoneInfo("Europe/Oslo"))
    rows = _rows(source.name, loaded_at)
    write_dataset(
        f"{source.name}{_PIPELINE_SUFFIX}",
        source.name,
        rows,
    )


def loaded_tables(source: Source) -> dict[str, list[dict]]:
    return read_dataset(f"{source.name}{_PIPELINE_SUFFIX}", source.name)


def _rows(source: str, loaded_at: datetime) -> DltResource:
    files = extracted_files(source)

    @dlt.transformer(
        data_from=files,
        name="rows",
        write_disposition="append",
        max_table_nesting=0,
    )
    def rows(item: dict) -> object:
        for row in read_extracted_item(item):
            row.data[LOAD_TIMESTAMP_COLUMN] = loaded_at
            yield row

    return rows()
