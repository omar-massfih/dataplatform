from collections.abc import Iterator

import boto3
import pytest
from moto import mock_aws

from ingestion.bucket import BucketError, Listed, open_bucket


@pytest.fixture
def s3_bucket(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "s3://ingestion")
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="ingestion")
        yield


def test_write_and_read_round_trip(s3_bucket: None) -> None:
    bucket = open_bucket()
    bucket.write("holidays/public_holidays/part.bin", b"ok")
    assert bucket.read("holidays/public_holidays/part.bin") == b"ok"


def test_glob_returns_keys(s3_bucket: None) -> None:
    bucket = open_bucket()
    bucket.write("holidays/public_holidays/a.bin", b"a")
    bucket.write("holidays/public_holidays/b.bin", b"b")
    bucket.write("other/table/c.bin", b"c")
    assert bucket.glob("holidays/public_holidays/*.bin") == [
        "holidays/public_holidays/a.bin",
        "holidays/public_holidays/b.bin",
    ]


def test_listed_returns_keys_and_modification_times(s3_bucket: None) -> None:
    bucket = open_bucket()
    bucket.write("holidays/public_holidays/a.bin", b"a")
    bucket.write("holidays/public_holidays/b.bin", b"b")
    bucket.write("other/table/c.bin", b"c")
    listed = bucket.listed("holidays/public_holidays/*.bin")
    keys = []
    for item in listed:
        keys.append(item.key)
    assert keys == [
        "holidays/public_holidays/a.bin",
        "holidays/public_holidays/b.bin",
    ]
    assert all(isinstance(item, Listed) and item.modified_at.tzinfo is not None for item in listed)


def test_listed_missing_pattern_is_empty(s3_bucket: None) -> None:
    assert open_bucket().listed("missing/*.bin") == []


def test_glob_missing_pattern_is_empty(s3_bucket: None) -> None:
    assert open_bucket().glob("missing/*.bin") == []


def test_open_exposes_bucket_url(s3_bucket: None) -> None:
    assert open_bucket().url == "s3://ingestion"


def test_missing_bucket_url_is_a_bucket_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    with pytest.raises(BucketError, match="DESTINATION__FILESYSTEM__BUCKET_URL"):
        open_bucket()


def test_blank_bucket_url_is_a_bucket_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "  ")
    with pytest.raises(BucketError, match="DESTINATION__FILESYSTEM__BUCKET_URL"):
        open_bucket()


def test_non_s3_bucket_url_is_a_bucket_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "file:///tmp/ingestion")
    with pytest.raises(BucketError, match="s3://"):
        open_bucket()
