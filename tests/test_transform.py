import sqlite3
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import boto3
import pytest
from dlt.destinations import sqlalchemy
from moto import mock_aws

from ingest.extract import extract
from ingest.load import load
from ingest.manifest import load_manifest
from ingest.transform import TRANSFORM_TIMESTAMP_COLUMN, TransformError, transform

ROWS = [("2026-05-17", "Syttende mai")]


def write_manifest(tmp_path: Path, name: str, base_url: str, primary_key: bool = True) -> str:
    key = "    primary_key: [date, local_name]\n" if primary_key else ""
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
{key}  resources:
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

    def destination(credentials: str) -> object:
        return sqlalchemy("sqlite:///" + path.as_posix())

    monkeypatch.setattr("ingest.warehouse.postgres", destination)
    return path


def source_name(tmp_path: Path) -> str:
    return f"holidays_{tmp_path.name.replace('-', '_')}"


def table_rows(path: Path, dataset: str) -> list[tuple[str, str]]:
    db = path.with_name(f"{path.stem}__{dataset}.db")
    with sqlite3.connect(db) as conn:
        rows = conn.execute(
            "select date, local_name from public_holidays order by date, local_name"
        ).fetchall()
        return [(str(date), str(name)) for date, name in rows]


def table_count(path: Path, dataset: str) -> int:
    db = path.with_name(f"{path.stem}__{dataset}.db")
    with sqlite3.connect(db) as conn:
        return int(conn.execute("select count(*) from public_holidays").fetchone()[0])


def transformed_stamps(path: Path, dataset: str) -> list[str]:
    db = path.with_name(f"{path.stem}__{dataset}.db")
    with sqlite3.connect(db) as conn:
        rows = conn.execute(f"select {TRANSFORM_TIMESTAMP_COLUMN} from public_holidays").fetchall()
        return [str(stamp) for (stamp,) in rows]


def test_transform_merges_loaded_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api))
    extract(source)
    load(source)
    transform(source)
    assert table_rows(sqlite_db, f"{name}_transform") == ROWS
    assert all(transformed_stamps(sqlite_db, f"{name}_transform"))
    assert table_count(sqlite_db, name) == 1


def test_two_extracts_before_load_keep_one_transformed_row(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api))
    extract(source)
    extract(source)
    load(source)
    transform(source)
    assert table_count(sqlite_db, name) == 2
    assert table_count(sqlite_db, f"{name}_transform") == 1
    assert table_rows(sqlite_db, f"{name}_transform") == ROWS


def test_second_load_keeps_one_transformed_row(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api))
    extract(source)
    load(source)
    transform(source)
    extract(source)
    load(source)
    transform(source)
    assert table_count(sqlite_db, name) == 2
    assert table_count(sqlite_db, f"{name}_transform") == 1
    assert table_rows(sqlite_db, f"{name}_transform") == ROWS


def test_missing_credentials_is_a_transform_error(
    tmp_path: Path, holidays_api: str, s3_bucket: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DESTINATION__POSTGRES__CREDENTIALS", raising=False)
    source = load_manifest(write_manifest(tmp_path, source_name(tmp_path), holidays_api))
    extract(source)
    with pytest.raises(TransformError, match="DESTINATION__POSTGRES__CREDENTIALS"):
        transform(source)


def test_missing_loaded_tables_is_a_transform_error(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    source = load_manifest(write_manifest(tmp_path, source_name(tmp_path), holidays_api))
    extract(source)
    with pytest.raises(TransformError, match="no loaded tables"):
        transform(source)


def test_missing_primary_key_is_a_transform_error(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api, primary_key=False))
    extract(source)
    load(source)
    with pytest.raises(TransformError, match="primary key"):
        transform(source)
