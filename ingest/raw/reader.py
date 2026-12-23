from datetime import datetime
from io import BytesIO
from typing import NamedTuple

from pyarrow.parquet import read_table

from ingest.bucket import open_bucket


class ReadRawError(Exception):
    pass


class RawFile(NamedTuple):
    key: str
    table: str
    modified_at: datetime
    rows: list[dict]


def raw_files(source: str) -> list[RawFile]:
    return [
        RawFile(item.key, _table(item.key), item.modified_at, [])
        for item in open_bucket().listed(f"{source}/*/*/*.parquet")
    ]


def read_raw_file(key: str) -> RawFile:
    bucket = open_bucket()
    modified = {item.key: item.modified_at for item in bucket.listed(key)}
    if key not in modified:
        raise ReadRawError(f"{key}: expected source/table/date/file.parquet")

    table_data = read_table(BytesIO(bucket.read(key)))
    return RawFile(key, _table(key), modified[key], table_data.to_pylist())


def _table(key: str) -> str:
    parts = key.split("/")

    if len(parts) != 4 or not parts[1]:
        raise ReadRawError(f"{key}: expected source/table/date/file.parquet")
    return parts[1]
