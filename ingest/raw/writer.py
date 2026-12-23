import uuid
from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from pyarrow import Table
from pyarrow.parquet import write_table

from ingest.bucket import Bucket


class Writer:
    def __init__(self, bucket: Bucket, source: str) -> None:
        self._bucket = bucket
        self._source = source

    def write(self, table: str, rows: list[dict]) -> str:
        now = datetime.now(ZoneInfo("Europe/Oslo"))
        name = f"{now:%Y%m%dT%H%M%S}.{uuid.uuid4().hex[:8]}"
        key = f"{self._source}/{table}/{now:%Y-%m-%d}/{name}.parquet"

        self._bucket.write(key, _parquet(rows))
        return key


def _parquet(rows: list[dict]) -> bytes:
    buffer = BytesIO()
    write_table(Table.from_pylist(rows), buffer)

    return buffer.getvalue()
