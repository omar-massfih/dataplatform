from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

import boto3
import pyarrow.parquet as pq
import pytest
from moto import mock_aws

from ingest.bucket import open as open_bucket
from ingest.landing.writer import Writer

ROWS = [
    {"date": "2026-05-17", "local_name": "Syttende mai"},
    {"date": "2026-05-17", "local_name": "Grunnlovsdag"},
]


@pytest.fixture
def s3_bucket(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "s3://ingest-landing")
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="ingest-landing")
        yield


def read_rows(key: str) -> list[dict]:
    table = pq.read_table(BytesIO(open_bucket().read(key)))
    return table.to_pylist()


def test_write_lands_parquet_under_the_source_table_and_date(s3_bucket: None) -> None:
    key = Writer(open_bucket(), "holidays").write("public_holidays", ROWS)
    source, table, day, name = key.split("/")
    oslo_today = datetime.now(ZoneInfo("Europe/Oslo")).strftime("%Y-%m-%d")
    assert source == "holidays"
    assert table == "public_holidays"
    assert day == oslo_today
    assert name.endswith(".parquet")
    assert read_rows(key) == ROWS


def test_write_adds_no_columns(s3_bucket: None) -> None:
    key = Writer(open_bucket(), "holidays").write("public_holidays", ROWS)
    table = pq.read_table(BytesIO(open_bucket().read(key)))
    assert table.column_names == ["date", "local_name"]


def test_second_write_appends_a_new_file(s3_bucket: None) -> None:
    writer = Writer(open_bucket(), "holidays")
    first = writer.write("public_holidays", ROWS)
    second = writer.write("public_holidays", ROWS)
    keys = open_bucket().glob("holidays/public_holidays/*/*.parquet")
    assert first != second
    assert keys == sorted([first, second])
    assert read_rows(first) == ROWS
    assert read_rows(second) == ROWS
