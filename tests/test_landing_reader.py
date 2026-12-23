import boto3
import pytest
from moto import mock_aws

from ingest.bucket import BucketError
from ingest.bucket import open as open_bucket
from ingest.landing.reader import LandedFile, read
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


def test_read_returns_landed_files(s3_bucket: None) -> None:
    key = Writer(open_bucket(), "holidays").write("public_holidays", ROWS)
    files = read("holidays")
    assert files == [LandedFile(key, "public_holidays", ROWS)]


def test_read_returns_each_landed_file(s3_bucket: None) -> None:
    writer = Writer(open_bucket(), "holidays")
    first = writer.write("public_holidays", ROWS)
    second = writer.write("public_holidays", ROWS)
    files = read("holidays")
    assert files == [LandedFile(key, "public_holidays", ROWS) for key in sorted([first, second])]


def test_read_returns_no_files_when_nothing_is_landed(s3_bucket: None) -> None:
    assert read("holidays") == []


def test_missing_bucket_url_is_a_bucket_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    with pytest.raises(BucketError, match="DESTINATION__FILESYSTEM__BUCKET_URL"):
        read("holidays")
