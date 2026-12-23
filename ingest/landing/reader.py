from datetime import datetime
from io import BytesIO
from typing import NamedTuple

import pyarrow.parquet as pq

from ingest.bucket import Bucket
from ingest.bucket import open as open_bucket


class ReadError(Exception):
    pass


class LandedFile(NamedTuple):
    key: str
    table: str
    modified_at: datetime
    rows: list[dict]


def landed_files(source: str) -> list[LandedFile]:
    return [
        LandedFile(item.key, _table(item.key), item.modified_at, [])
        for item in open_bucket().listed(f"{source}/*/*/*.parquet")
    ]


def read(source: str) -> list[LandedFile]:
    bucket = open_bucket()
    files: list[LandedFile] = []

    for item in landed_files(source):
        files.append(_file(bucket, item.key, item.table, item.modified_at))

    return files


def read_file(key: str) -> LandedFile:
    bucket = open_bucket()
    modified = {item.key: item.modified_at for item in bucket.listed(key)}
    if key not in modified:
        raise ReadError(f"{key}: expected source/table/date/file.parquet")

    return _file(bucket, key, _table(key), modified[key])


def _file(bucket: Bucket, key: str, table: str, modified_at: datetime) -> LandedFile:
    parquet = pq.read_table(BytesIO(bucket.read(key)))
    return LandedFile(key, table, modified_at, parquet.to_pylist())


def _table(key: str) -> str:
    parts = key.split("/")

    if len(parts) != 4 or not parts[1]:
        raise ReadError(f"{key}: expected source/table/date/file.parquet")
    return parts[1]
