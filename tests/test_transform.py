import json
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
from ingest.manifest import Source, load_manifest
from ingest.transform import VALID_FROM_COLUMN, VALID_TO_COLUMN, TransformError, transform

ROWS = [("2026-05-17", "Syttende mai")]


def write_manifest(
    tmp_path: Path, name: str, base_url: str, primary_key: str = "[date, local_name]"
) -> str:
    key = f"    primary_key: {primary_key}\n" if primary_key else ""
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
    local_name = "Syttende mai"

    def do_GET(self) -> None:
        body = json.dumps([{"date": "2026-05-17", "localName": self.local_name}]).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def holidays_api() -> Iterator[str]:
    HolidaysHandler.local_name = "Syttende mai"
    yield from serve(HolidaysHandler)


@pytest.fixture
def s3_bucket(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "s3://ingest")
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="ingest")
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


def ingest(source: Source) -> None:
    extract(source)
    load(source)


def transform_rows(path: Path, dataset: str) -> list[tuple[str, str, str, str | None]]:
    db = path.with_name(f"{path.stem}__{dataset}.db")
    with sqlite3.connect(db) as conn:
        rows = conn.execute(
            f"""
            select date, local_name, {VALID_FROM_COLUMN}, {VALID_TO_COLUMN}
            from public_holidays
            order by {VALID_FROM_COLUMN}, local_name
            """
        ).fetchall()
        return [
            (
                str(date),
                str(name),
                str(valid_from),
                None if valid_to is None else str(valid_to),
            )
            for date, name, valid_from, valid_to in rows
        ]


def test_transform_opens_current_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api))
    ingest(source)
    transform(source)
    rows = transform_rows(sqlite_db, f"{name}_transform")
    assert [(date, local_name) for date, local_name, _, _ in rows] == ROWS
    assert all(valid_from for _, _, valid_from, _ in rows)
    assert all(valid_to is None for _, _, _, valid_to in rows)


def test_unchanged_rerun_keeps_valid_from(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api))
    ingest(source)
    transform(source)
    first = transform_rows(sqlite_db, f"{name}_transform")
    extract(source)
    load(source)
    transform(source)
    assert transform_rows(sqlite_db, f"{name}_transform") == first


def test_changed_row_closes_previous_version(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    source = load_manifest(write_manifest(tmp_path, name, holidays_api, primary_key="[date]"))
    ingest(source)
    transform(source)
    HolidaysHandler.local_name = "National day"
    ingest(source)
    transform(source)
    rows = transform_rows(sqlite_db, f"{name}_transform")
    assert len(rows) == 2
    closed, current = rows
    assert closed[0:2] == ("2026-05-17", "Syttende mai")
    assert closed[3] is not None
    assert current[0:2] == ("2026-05-17", "National day")
    assert current[3] is None
    assert closed[2] <= current[2]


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
    source = load_manifest(write_manifest(tmp_path, name, holidays_api))
    ingest(source)
    without_key = load_manifest(write_manifest(tmp_path, name, holidays_api, primary_key=""))
    with pytest.raises(TransformError, match="primary key"):
        transform(without_key)
