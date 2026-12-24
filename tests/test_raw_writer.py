from collections.abc import Iterator
from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

import boto3
import pytest
from moto import mock_aws
from pyarrow.parquet import read_table

from ingestion.bucket import BucketError, open_bucket
from ingestion.raw import write_raw_file

ROWS = [
    {"date": "2026-05-17", "local_name": "Syttende mai"},
    {"date": "2026-05-17", "local_name": "Grunnlovsdag"},
]


@pytest.fixture
def s3_bucket(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "s3://ingestion")
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="ingestion")
        yield


def read_rows(key: str) -> list[dict]:
    table = read_table(BytesIO(open_bucket().read(key)))
    return table.to_pylist()


def test_write_raw_file_stores_parquet_under_the_source_table_and_date(s3_bucket: None) -> None:
    key = write_raw_file("holidays", "public_holidays", ROWS)
    source, table, day, name = key.split("/")
    oslo_today = datetime.now(ZoneInfo("Europe/Oslo")).strftime("%Y-%m-%d")
    assert source == "holidays"
    assert table == "public_holidays"
    assert day == oslo_today
    assert name.endswith(".parquet")
    assert read_rows(key) == ROWS


def test_write_raw_file_adds_no_columns(s3_bucket: None) -> None:
    key = write_raw_file("holidays", "public_holidays", ROWS)
    table = read_table(BytesIO(open_bucket().read(key)))
    assert table.column_names == ["date", "local_name"]


def test_second_write_raw_file_appends_a_new_file(s3_bucket: None) -> None:
    first = write_raw_file("holidays", "public_holidays", ROWS)
    second = write_raw_file("holidays", "public_holidays", ROWS)
    keys = open_bucket().glob("holidays/public_holidays/*/*.parquet")
    assert first != second
    assert keys == sorted([first, second])
    assert read_rows(first) == ROWS
    assert read_rows(second) == ROWS


def test_missing_bucket_url_is_a_bucket_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    with pytest.raises(BucketError, match="DESTINATION__FILESYSTEM__BUCKET_URL"):
        write_raw_file("holidays", "public_holidays", ROWS)
