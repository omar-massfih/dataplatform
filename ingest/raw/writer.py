import uuid
from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from pyarrow import Table
from pyarrow.parquet import write_table

from ingest.bucket import open_bucket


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
