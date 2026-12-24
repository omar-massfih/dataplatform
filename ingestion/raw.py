import uuid
from datetime import datetime
from io import BytesIO
from typing import NamedTuple
from zoneinfo import ZoneInfo

from pyarrow import Table
from pyarrow.parquet import read_table, write_table

from ingestion.bucket import open_bucket


class ReadRawError(Exception):
    pass


class RawFile(NamedTuple):
    key: str
    table: str
    modified_at: datetime
    rows: list[dict]


def raw_files(source: str) -> list[RawFile]:
    files = []
    for item in open_bucket().listed(f"{source}/*/*/*.parquet"):
        files.append(RawFile(item.key, _table(item.key), item.modified_at, []))
    return files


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


def write_raw_file(source: str, table: str, rows: list[dict]) -> str:
    now = datetime.now(ZoneInfo("Europe/Oslo"))
    name = f"{now:%Y%m%dT%H%M%S}.{uuid.uuid4().hex[:8]}"
    key = f"{source}/{table}/{now:%Y-%m-%d}/{name}.parquet"

    open_bucket().write(key, _parquet(rows))
    return key


def _parquet(rows: list[dict]) -> bytes:
    buffer = BytesIO()
    write_table(Table.from_pylist(rows), buffer)
    return buffer.getvalue()
