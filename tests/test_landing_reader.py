import boto3
import pytest
from moto import mock_aws

from ingest.bucket import BucketError, open_bucket
from ingest.landing.reader import landed_files, read_file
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


def test_read_file_returns_landed_rows(s3_bucket: None) -> None:
    key = Writer(open_bucket(), "holidays").write("public_holidays", ROWS)
    files = landed_files("holidays")
    landed = read_file(key)
    assert len(files) == 1
    assert files[0].key == key
    assert landed.table == "public_holidays"
    assert landed.rows == ROWS
    assert landed.modified_at.tzinfo is not None


def test_landed_files_returns_files_without_rows(s3_bucket: None) -> None:
    key = Writer(open_bucket(), "holidays").write("public_holidays", ROWS)
    files = landed_files("holidays")
    assert len(files) == 1
    assert files[0].key == key
    assert files[0].table == "public_holidays"
    assert files[0].rows == []
    assert files[0].modified_at.tzinfo is not None


def test_read_file_returns_each_landed_file(s3_bucket: None) -> None:
    writer = Writer(open_bucket(), "holidays")
    first = writer.write("public_holidays", ROWS)
    second = writer.write("public_holidays", ROWS)
    files = landed_files("holidays")
    assert [file.key for file in files] == sorted([first, second])
    assert all(read_file(file.key).rows == ROWS for file in files)


def test_landed_files_returns_no_files_when_nothing_is_landed(s3_bucket: None) -> None:
    assert landed_files("holidays") == []


def test_missing_bucket_url_is_a_bucket_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    with pytest.raises(BucketError, match="DESTINATION__FILESYSTEM__BUCKET_URL"):
        landed_files("holidays")
