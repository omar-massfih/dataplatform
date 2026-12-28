import os
from collections.abc import Iterator

import dlt
import dlt.destinations
from dlt.common.schema import Schema
from dlt.common.typing import TDataItem
from dlt.sources import DltResource
from dlt.sources.filesystem import FileItem, filesystem, read_parquet
from pyarrow import Table

from sources.source import Source

_BUCKET_URL = "DESTINATION__FILESYSTEM__BUCKET_URL"
_PIPELINE_SUFFIX = "_extract"


def extract(source: Source) -> None:
    for table, rows in source.records_by_table():
        write_extracted_file(source.name, table, rows)


def list_extracted_files(source: str) -> list[FileItem]:
    items: list[FileItem] = []
    bucket_url = os.environ.get(_BUCKET_URL, "").strip()
    listed_files = filesystem(
        bucket_url=bucket_url,
        file_glob=f"{source}/*/*.parquet",
    )
    for listed_file in listed_files:
        items.append(listed_file)
    return items


def incremental_extracted_files(source: str) -> DltResource:
    items = list_extracted_files(source)

    @dlt.resource(
        name="extracted_files",
        primary_key="relative_path",
        incremental=dlt.sources.incremental("modification_date"),
    )
    def listed() -> object:
        yield from items

    return listed()


def _read_extracted_file(key: str) -> DltResource:
    bucket_url = os.environ.get(_BUCKET_URL, "").strip()
    files = filesystem(
        bucket_url=bucket_url,
        file_glob=key,
    )
    return files | read_parquet()


def read_extracted_rows(item: FileItem) -> Iterator[TDataItem]:
    relative_path = item["relative_path"]
    table = relative_path.split("/")[1]
    for row in _read_extracted_file(relative_path):
        yield dlt.mark.with_table_name(row, table)


def write_extracted_file(source: str, table: str, rows: list[dict]) -> None:
    pipeline = _pipeline(source)
    data = Table.from_pylist(rows)
    pipeline.run(
        data,
        table_name=table,
        write_disposition="append",
        loader_file_format="parquet",
        schema=Schema(f"{source}{_PIPELINE_SUFFIX}"),
    )


def _pipeline(source: str) -> dlt.Pipeline:
    destination = dlt.destinations.filesystem(warn_unsafe_layout_separators=False)
    return dlt.pipeline(
        pipeline_name=f"{source}{_PIPELINE_SUFFIX}",
        destination=destination,
        dataset_name=source,
    )
