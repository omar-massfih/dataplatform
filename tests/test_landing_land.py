from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path
from threading import Thread

import boto3
import pyarrow.parquet as pq
import pytest
from moto import mock_aws

from ingest.bucket import BucketError
from ingest.bucket import open as open_bucket
from ingest.landing.land import land
from ingest.manifest import ManifestError, load_manifest

ROWS = [{"date": "2026-05-17", "localName": "Syttende mai"}]


def write_manifest(tmp_path: Path, text: str) -> str:
    path = tmp_path / "holidays.yaml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def manifest(base_url: str) -> str:
    return f"""
apiVersion: ingest.dataplatform/v1
kind: RestApi
metadata:
  name: holidays
spec:
  client:
    base_url: {base_url}
    paginator: single_page
  resource_defaults:
    table_name: public_holidays
  resources:
    - name: no_2026
      endpoint:
        path: PublicHolidays/2026/NO
    - name: no_2027
      endpoint:
        path: PublicHolidays/2027/NO
"""


def serve(handler: type[BaseHTTPRequestHandler]) -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        thread.join()


class HolidaysHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = b'[{"date":"2026-05-17","localName":"Syttende mai"}]'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


class MissingHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def holidays_api() -> Iterator[str]:
    yield from serve(HolidaysHandler)


@pytest.fixture
def missing_api() -> Iterator[str]:
    yield from serve(MissingHandler)


@pytest.fixture
def s3_bucket(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "s3://ingest-landing")
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="ingest-landing")
        yield


def landed_keys() -> list[str]:
    return open_bucket().glob("holidays/public_holidays/*/*.parquet")


def read_rows(key: str) -> list[dict]:
    table = pq.read_table(BytesIO(open_bucket().read(key)))
    return table.to_pylist()


def test_lands_records_as_parquet(tmp_path: Path, holidays_api: str, s3_bucket: None) -> None:
    land(load_manifest(write_manifest(tmp_path, manifest(holidays_api))))
    keys = landed_keys()
    assert len(keys) == 2
    assert read_rows(keys[0]) == ROWS
    assert read_rows(keys[1]) == ROWS


def test_second_land_appends_new_files(tmp_path: Path, holidays_api: str, s3_bucket: None) -> None:
    source = load_manifest(write_manifest(tmp_path, manifest(holidays_api)))
    land(source)
    first = landed_keys()
    land(source)
    keys = landed_keys()
    assert len(first) == 2
    assert len(keys) == 4
    assert set(first) < set(keys)


def test_fetch_failure_is_a_manifest_error(
    tmp_path: Path, missing_api: str, s3_bucket: None
) -> None:
    source = load_manifest(write_manifest(tmp_path, manifest(missing_api)))
    with pytest.raises(ManifestError):
        land(source)
    assert landed_keys() == []


def test_missing_bucket_url_is_a_bucket_error(
    tmp_path: Path, holidays_api: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    source = load_manifest(write_manifest(tmp_path, manifest(holidays_api)))
    with pytest.raises(BucketError, match="DESTINATION__FILESYSTEM__BUCKET_URL"):
        land(source)
