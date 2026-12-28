import json
import sqlite3
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest
from dlt.destinations import sqlalchemy

from extract import extract
from load import load
from manifest import load_manifest, open_source
from transform import VALID_FROM_COLUMN, VALID_TO_COLUMN, transform
from warehouse import WarehouseError, read_dataset

ROWS = [("2026-05-17", "Syttende mai")]


def write_manifest(
    tmp_path: Path, name: str, base_url: str, primary_key: str = "[date, local_name]"
) -> str:
    if primary_key:
        key = f"    primary_key: {primary_key}\n"
    else:
        key = ""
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
        length = len(body)
        content_length = str(length)
        self.send_header("Content-Length", content_length)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


class NestedHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = json.dumps(
            [
                {
                    "date": "2026-05-17",
                    "localName": "Syttende mai",
                    "area": {"type": "Polygon", "coordinates": [[[10.7, 59.9]]]},
                }
            ]
        ).encode()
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
    HolidaysHandler.local_name = "Syttende mai"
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

    def destination(credentials: str) -> object:
        return sqlalchemy("sqlite:///" + path.as_posix())

    monkeypatch.setattr("warehouse.postgres", destination)
    return path


def source_name(tmp_path: Path) -> str:
    return f"holidays_{tmp_path.name.replace('-', '_')}"


def transform_row(
    date: object, name: object, valid_from: object, valid_to: object
) -> tuple[str, str, str, str | None]:
    valid_to_text = None
    if valid_to is not None:
        valid_to_text = str(valid_to)
    return str(date), str(name), str(valid_from), valid_to_text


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
        transformed = []
        for date, name, valid_from, valid_to in rows:
            row = transform_row(date, name, valid_from, valid_to)
            transformed.append(row)
        return transformed


def test_transform_opens_current_rows(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    load(source)
    transform(source)
    rows = transform_rows(sqlite_db, f"{name}_transform")
    current = []
    for date, local_name, _, _ in rows:
        current.append((date, local_name))
    assert current == ROWS
    assert all(valid_from for _, _, valid_from, _ in rows)
    assert all(valid_to is None for _, _, _, valid_to in rows)


def test_unchanged_rerun_keeps_valid_from(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    load(source)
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
    path = write_manifest(tmp_path, name, holidays_api, primary_key="[date]")
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    load(source)
    transform(source)
    HolidaysHandler.local_name = "National day"
    extract(source)
    load(source)
    transform(source)
    rows = transform_rows(sqlite_db, f"{name}_transform")
    assert len(rows) == 2
    closed, current = rows
    assert closed[0:2] == ("2026-05-17", "Syttende mai")
    assert closed[3] is not None
    assert current[0:2] == ("2026-05-17", "National day")
    assert current[3] is None
    assert closed[2] <= current[2]


def test_transform_collapses_changes_between_runs(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api, primary_key="[date]")
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    load(source)
    transform(source)
    HolidaysHandler.local_name = "Intermediate"
    extract(source)
    load(source)
    HolidaysHandler.local_name = "Final"
    extract(source)
    load(source)
    transform(source)
    rows = transform_rows(sqlite_db, f"{name}_transform")
    assert len(rows) == 2
    closed, current = rows
    assert closed[0:2] == ("2026-05-17", "Syttende mai")
    assert closed[3] is not None
    assert current[0:2] == ("2026-05-17", "Final")
    assert current[3] is None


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
        transform(source)


def test_transform_without_loaded_tables_writes_nothing(
    tmp_path: Path, holidays_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, holidays_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    transform(source)
    db = sqlite_db.with_name(f"{sqlite_db.stem}__{name}_transform.db")
    assert not db.exists()


def test_transform_keeps_nested_columns_on_the_parent_table(
    tmp_path: Path, nested_api: str, s3_bucket: None, sqlite_db: Path
) -> None:
    name = source_name(tmp_path)
    path = write_manifest(tmp_path, name, nested_api)
    manifest = load_manifest(path)
    source = open_source(manifest)
    extract(source)
    load(source)
    transform(source)
    transformed = read_dataset(f"{name}_transform", f"{name}_transform")
    tables = []
    for table in transformed:
        tables.append(table)
    assert tables == ["public_holidays"]
    row = transformed["public_holidays"][0]
    assert "loaded_at" not in row
    assert "area" in row
    assert "area__type" not in row
    assert "area__coordinates" not in row
