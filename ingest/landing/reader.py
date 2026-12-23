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
    rows: list[dict]


def read(source: str) -> list[LandedFile]:
    bucket = open_bucket()
    return [_file(bucket, key) for key in bucket.glob(f"{source}/*/*/*.parquet")]


def _file(bucket: Bucket, key: str) -> LandedFile:
    parquet = pq.read_table(BytesIO(bucket.read(key)))
    return LandedFile(key, _table(key), parquet.to_pylist())


def _table(key: str) -> str:
    parts = key.split("/")
    if len(parts) != 4 or not parts[1]:
        raise ReadError(f"{key}: expected source/table/date/file.parquet")
    return parts[1]
