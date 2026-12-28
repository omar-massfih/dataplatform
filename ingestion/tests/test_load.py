import sqlite3
from collections.abc import Iterator
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest
from dlt.common.exceptions import DltException
from dlt.destinations import sqlalchemy
from pydantic import ValidationError

from extract import extract
from load import load, loaded_tables
from manifest import load_manifest, open_source
from warehouse import WarehouseError

ROWS = [("2026-05-17", "Syttende mai")]


def write_manifest(tmp_path: Path, name: str, base_url: str) -> str:
    path = tmp_path / "holidays.yaml"
    path.write_text(
        f"""
apiVersion: ingestion.dataplatform/v1
kind: RestApi
metadata:
  name: {name}
spec:
  client:
    base_url: {base_url}
    paginator: single_page
  resource_defaults:
    table_name: public_holidays
    primary_key: [date, local_name]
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
        length = len(body)
        content_length = str(length)
        self.send_header("Content-Length", content_length)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


class NestedHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = (
            b'[{"date":"2026-05-17","localName":"Syttende mai",'
            b'"area":{"type":"Polygon","coordinates":[[[10.7,59.9]]]}}]'
        )
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        length = len(body)
        content_length = str(length)
        self.send_header("Content-Length", content_length)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def holidays_api() -> Iterator[str]:
    yield from serve(HolidaysHandler)


@pytest.fixture
def nested_api() -> Iterator[str]:
    yield from serve(NestedHandler)


@pytest.fixture
def sqlite_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "warehouse.db"
    monkeypatch.setenv(
        "DESTINATION__POSTGRES__CREDENTIALS",
        "postgresql://ingestion:ingestion@127.0.0.1/postgres",
    )
    monkeypatch.setattr(
        "warehouse.postgres",
        lambda credentials: sqlalchemy("sqlite:///" + path.as_posix()),
    )
    return path


def source_name(tmp_path: Path) -> str:
    return f"holidays_{tmp_path.name.replace('-', '_')}"


def loaded_rows(path: Path, dataset: str) -> list[tuple[str, str]]:
    db = path.with_name(f"{path.stem}__{dataset}.db")
    with sqlite3.connect(db) as conn:
        rows = conn.execute(
            "select date, local_name from public_holidays order by date, local_name"
        ).fetchall()
        loaded = []
        for date, name in rows:
            loaded.append((str(date), str(name)))
        return loaded


def loaded_count(path: Path, dataset: str) -> int:
    db = path.with_name(f"{path.stem}__{dataset}.db")
    with sqlite3.connect(db) as conn:
        return int(conn.execute("select count(*) from public_holidays").fetchone()[0])


def loaded_stamps(path: Path, dataset: str) -> list[str]:
    db = path.with_name(f"{path.stem}__{dataset}.db")
    with sqlite3.connect(db) as conn:
        rows = conn.execute("select loaded_at from public_holidays").fetchall()
        stamps = []
        for (stamp,) in rows:
            text = str(stamp)
            stamps.append(text)
        return stamps


def test_load_appends_extracted_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    load(source)
    assert loaded_rows(sqlite_db, name) == ROWS
    stamps = loaded_stamps(sqlite_db, name)
    assert all(stamps)


def test_second_load_keeps_appended_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    load(source)
    load(source)
    assert loaded_count(sqlite_db, name) == 1


def test_second_extract_appends_new_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    load(source)
    extract(source)
    load(source)
    assert loaded_count(sqlite_db, name) == 2
    assert loaded_rows(sqlite_db, name) == ROWS + ROWS


def test_missing_credentials_is_a_warehouse_error(
    tmp_path: Path, holidays_api: str, s3_bucket: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DESTINATION__POSTGRES__CREDENTIALS", raising=False)
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    with pytest.raises(WarehouseError, match="DESTINATION__POSTGRES__CREDENTIALS"):
        load(source)


def test_missing_bucket_url_is_a_dlt_error(
    tmp_path: Path, holidays_api: str, sqlite_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    with pytest.raises(DltException):
        load(source)


def test_load_without_extracted_files_writes_nothing(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    load(source)
    assert loaded_tables(source) == {}


def test_loaded_tables_returns_loaded_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    load(source)
    loaded = loaded_tables(source)
    rows = loaded["public_holidays"]
    pairs = []
    for row in rows:
        pairs.append((row.values["date"], row.values["local_name"]))
    assert pairs == ROWS
    assert all(isinstance(row.loaded_at, datetime) for row in rows)
    assert all("loaded_at" not in row.values for row in rows)
    assert all(not key.startswith("_dlt") for row in rows for key in row.values)


def test_loaded_tables_rejects_invalid_loaded_timestamp(
    tmp_path: Path, holidays_api: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    monkeypatch.setattr(
        "load.read_dataset",
        lambda pipeline_name, dataset_name: {"public_holidays": [{"loaded_at": "invalid"}]},
    )
    with pytest.raises(ValidationError, match="loaded_at"):
        loaded_tables(source)


def test_loaded_tables_returns_no_tables_before_load(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    assert loaded_tables(source) == {}


def test_loaded_tables_missing_credentials_is_a_warehouse_error(
    tmp_path: Path, holidays_api: str, s3_bucket: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DESTINATION__POSTGRES__CREDENTIALS", raising=False)
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    with pytest.raises(WarehouseError, match="DESTINATION__POSTGRES__CREDENTIALS"):
        loaded_tables(source)


def test_load_keeps_nested_columns_on_the_parent_table(
    tmp_path: Path, nested_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, nested_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    load(source)
    loaded = loaded_tables(source)
    tables = []
    for table in loaded:
        tables.append(table)
    assert tables == ["public_holidays"]
    row = loaded["public_holidays"][0].values
    assert "area" in row
    assert "area__type" not in row
    assert "area__coordinates" not in row
