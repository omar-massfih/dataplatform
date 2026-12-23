import sqlite3
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import boto3
import pytest
from dlt.destinations import sqlalchemy
from moto import mock_aws

from ingest.bucket import BucketError
from ingest.extract import EXTRACT_TIMESTAMP_COLUMN, ExtractError, extract, extracted_tables
from ingest.landing.land import land
from ingest.manifest import load_manifest

ROWS = [("2026-05-17", "Syttende mai")]


def write_manifest(tmp_path: Path, name: str, base_url: str) -> str:
    path = tmp_path / "holidays.yaml"
    path.write_text(
        f"""
apiVersion: ingest.dataplatform/v1
kind: RestApi
metadata:
  name: {name}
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
""",
        encoding="utf-8",
    )
    return str(path)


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


@pytest.fixture
def holidays_api() -> Iterator[str]:
    yield from serve(HolidaysHandler)


@pytest.fixture
def s3_bucket(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "s3://ingest-landing")
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="ingest-landing")
        yield


@pytest.fixture
def sqlite_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "warehouse.db"
    monkeypatch.setenv(
        "DESTINATION__POSTGRES__CREDENTIALS",
        "postgresql://ingest:ingest@127.0.0.1/postgres",
    )
    monkeypatch.setattr(
        "ingest.warehouse.postgres",
        lambda credentials: sqlalchemy("sqlite:///" + path.as_posix()),
    )
    return path


def source_name(tmp_path: Path) -> str:
    return f"holidays_{tmp_path.name.replace('-', '_')}"


def extracted_rows(path: Path, dataset: str) -> list[tuple[str, str]]:
    db = path.with_name(f"{path.stem}__{dataset}.db")
    with sqlite3.connect(db) as conn:
        rows = conn.execute(
            "select date, local_name from public_holidays order by date, local_name"
        ).fetchall()
        return [(str(date), str(name)) for date, name in rows]


def extracted_count(path: Path, dataset: str) -> int:
    db = path.with_name(f"{path.stem}__{dataset}.db")
    with sqlite3.connect(db) as conn:
        return int(conn.execute("select count(*) from public_holidays").fetchone()[0])


def extracted_stamps(path: Path, dataset: str) -> list[str]:
    db = path.with_name(f"{path.stem}__{dataset}.db")
    with sqlite3.connect(db) as conn:
        rows = conn.execute(f"select {EXTRACT_TIMESTAMP_COLUMN} from public_holidays").fetchall()
        return [str(stamp) for (stamp,) in rows]


def test_extract_appends_landed_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api))
    land(source)
    extract(source)
    assert extracted_rows(sqlite_db, name) == ROWS
    assert all(extracted_stamps(sqlite_db, name))


def test_second_extract_keeps_appended_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api))
    land(source)
    extract(source)
    extract(source)
    assert extracted_count(sqlite_db, name) == 1


def test_second_landing_appends_new_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api))
    land(source)
    extract(source)
    land(source)
    extract(source)
    assert extracted_count(sqlite_db, name) == 2
    assert extracted_rows(sqlite_db, name) == ROWS + ROWS


def test_missing_credentials_is_an_extract_error(
    tmp_path: Path, holidays_api: str, s3_bucket: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DESTINATION__POSTGRES__CREDENTIALS", raising=False)
    source = load_manifest(write_manifest(tmp_path, source_name(tmp_path), holidays_api))
    land(source)
    with pytest.raises(ExtractError, match="DESTINATION__POSTGRES__CREDENTIALS"):
        extract(source)


def test_missing_bucket_url_is_a_bucket_error(
    tmp_path: Path, holidays_api: str, sqlite_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = load_manifest(write_manifest(tmp_path, source_name(tmp_path), holidays_api))
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    with pytest.raises(BucketError, match="DESTINATION__FILESYSTEM__BUCKET_URL"):
        extract(source)


def test_missing_landed_files_is_an_extract_error(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    source = load_manifest(write_manifest(tmp_path, source_name(tmp_path), holidays_api))
    with pytest.raises(ExtractError, match="no landed files"):
        extract(source)


def test_extracted_tables_returns_extracted_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api))
    land(source)
    extract(source)
    extracted = extracted_tables(source)
    rows = extracted["public_holidays"]
    assert [(row["date"], row["local_name"]) for row in rows] == ROWS
    assert all(row[EXTRACT_TIMESTAMP_COLUMN] for row in rows)
    assert all(not key.startswith("_dlt") for row in rows for key in row)


def test_extracted_tables_returns_no_tables_before_extract(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    source = load_manifest(write_manifest(tmp_path, source_name(tmp_path), holidays_api))
    land(source)
    assert extracted_tables(source) == {}


def test_extracted_tables_missing_credentials_is_an_extract_error(
    tmp_path: Path, holidays_api: str, s3_bucket: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DESTINATION__POSTGRES__CREDENTIALS", raising=False)
    source = load_manifest(write_manifest(tmp_path, source_name(tmp_path), holidays_api))
    with pytest.raises(ExtractError, match="DESTINATION__POSTGRES__CREDENTIALS"):
        extracted_tables(source)
