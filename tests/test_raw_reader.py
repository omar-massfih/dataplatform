from collections.abc import Iterator

import boto3
import pytest
from moto import mock_aws

from ingestion.bucket import BucketError
from ingestion.raw import raw_files, read_raw_file, write_raw_file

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


def test_read_raw_file_returns_raw_rows(s3_bucket: None) -> None:
    key = write_raw_file("holidays", "public_holidays", ROWS)
    files = raw_files("holidays")
    raw_file = read_raw_file(key)
    assert len(files) == 1
    assert files[0].key == key
    assert raw_file.table == "public_holidays"
    assert raw_file.rows == ROWS
    assert raw_file.modified_at.tzinfo is not None


def test_raw_files_returns_files_without_rows(s3_bucket: None) -> None:
    key = write_raw_file("holidays", "public_holidays", ROWS)
    files = raw_files("holidays")
    assert len(files) == 1
    assert files[0].key == key
    assert files[0].table == "public_holidays"
    assert files[0].rows == []
    assert files[0].modified_at.tzinfo is not None


def test_read_raw_file_returns_each_raw_file(s3_bucket: None) -> None:
    first = write_raw_file("holidays", "public_holidays", ROWS)
    second = write_raw_file("holidays", "public_holidays", ROWS)
    files = raw_files("holidays")
    keys = []
    for file in files:
        keys.append(file.key)
    assert keys == sorted([first, second])
    assert all(read_raw_file(file.key).rows == ROWS for file in files)


def test_raw_files_returns_no_files_when_bucket_is_empty(s3_bucket: None) -> None:
    assert raw_files("holidays") == []


def test_missing_bucket_url_is_a_bucket_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    with pytest.raises(BucketError, match="DESTINATION__FILESYSTEM__BUCKET_URL"):
        raw_files("holidays")
