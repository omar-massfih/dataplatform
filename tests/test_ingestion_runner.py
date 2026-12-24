import sqlite3
import sys
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path
from threading import Thread

import boto3
import pytest
from dlt.common.exceptions import DltException
from dlt.destinations import sqlalchemy
from moto import mock_aws
from pyarrow.parquet import read_table

from ingestion.bucket import BucketError, open_bucket
from ingestion.ingestion_runner.main import main
from ingestion.manifest import ManifestError
from ingestion.warehouse import WarehouseError

ROWS = [{"date": "2026-05-17", "localName": "Syttende mai"}]
LOADED = [("2026-05-17", "Syttende mai")]


def write_manifest(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def manifest(name: str, base_url: str) -> str:
    return f"""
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
"""


def set_argv(monkeypatch: pytest.MonkeyPatch, *paths: str) -> None:
    monkeypatch.setattr(sys, "argv", ["main.py", *paths])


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
def s3_bucket(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "s3://ingestion")
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="ingestion")
        yield


@pytest.fixture
def sqlite_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "warehouse.db"
    monkeypatch.setenv(
        "DESTINATION__POSTGRES__CREDENTIALS",
        "postgresql://ingestion:ingestion@127.0.0.1/postgres",
    )

    def destination(credentials: str) -> object:
        return sqlalchemy("sqlite:///" + path.as_posix())

    monkeypatch.setattr("ingestion.warehouse.postgres", destination)
    return path


def source_name(tmp_path: Path, prefix: str) -> str:
    return f"{prefix}_{tmp_path.name.replace('-', '_')}"


def read_rows(key: str) -> list[dict]:
    table = read_table(BytesIO(open_bucket().read(key)))
    return table.to_pylist()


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


def test_main_extracts_loads_and_transforms_one_manifest(
    tmp_path: Path,
    holidays_api: str,
    s3_bucket: None,
    sqlite_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = source_name(tmp_path, "holidays")
    path = write_manifest(tmp_path, "holidays.yaml", manifest(name, holidays_api))
    set_argv(monkeypatch, path)
    main()
    keys = open_bucket().glob(f"{name}/public_holidays/*/*.parquet")
    assert len(keys) == 1
    assert read_rows(keys[0]) == ROWS
    assert loaded_rows(sqlite_db, name) == LOADED
    assert loaded_rows(sqlite_db, f"{name}_transform") == LOADED


def test_main_extracts_loads_and_transforms_several_manifests(
    tmp_path: Path,
    holidays_api: str,
    s3_bucket: None,
    sqlite_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    holidays = source_name(tmp_path, "holidays")
    weather = source_name(tmp_path, "weather")
    first = write_manifest(tmp_path, "holidays.yaml", manifest(holidays, holidays_api))
    second = write_manifest(tmp_path, "weather.yaml", manifest(weather, holidays_api))
    set_argv(monkeypatch, first, second)
    main()
    holidays_keys = open_bucket().glob(f"{holidays}/public_holidays/*/*.parquet")
    weather_keys = open_bucket().glob(f"{weather}/public_holidays/*/*.parquet")
    assert len(holidays_keys) == 1
    assert len(weather_keys) == 1
    assert read_rows(holidays_keys[0]) == ROWS
    assert read_rows(weather_keys[0]) == ROWS
    assert loaded_rows(sqlite_db, holidays) == LOADED
    assert loaded_rows(sqlite_db, weather) == LOADED
    assert loaded_rows(sqlite_db, f"{holidays}_transform") == LOADED
    assert loaded_rows(sqlite_db, f"{weather}_transform") == LOADED


def test_main_without_paths_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    set_argv(monkeypatch)
    with pytest.raises(SystemExit, match="expected a manifest path"):
        main()


def test_main_missing_file_is_an_os_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = str(tmp_path / "missing.yaml")
    set_argv(monkeypatch, path)
    with pytest.raises(OSError, match="missing.yaml"):
        main()


def test_main_invalid_manifest_is_a_manifest_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_manifest(tmp_path, "holidays.yaml", "kind: RestApi\n")
    set_argv(monkeypatch, path)
    with pytest.raises(ManifestError):
        main()


def test_main_fetch_failure_is_a_dlt_error(
    tmp_path: Path, missing_api: str, s3_bucket: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = source_name(tmp_path, "holidays")
    path = write_manifest(tmp_path, "holidays.yaml", manifest(name, missing_api))
    set_argv(monkeypatch, path)
    with pytest.raises(DltException):
        main()
    assert open_bucket().glob(f"{name}/public_holidays/*/*.parquet") == []


def test_main_missing_bucket_url_is_a_bucket_error(
    tmp_path: Path, holidays_api: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    name = source_name(tmp_path, "holidays")
    path = write_manifest(tmp_path, "holidays.yaml", manifest(name, holidays_api))
    set_argv(monkeypatch, path)
    with pytest.raises(BucketError, match="DESTINATION__FILESYSTEM__BUCKET_URL"):
        main()


def test_main_missing_credentials_is_a_warehouse_error(
    tmp_path: Path,
    holidays_api: str,
    s3_bucket: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DESTINATION__POSTGRES__CREDENTIALS", raising=False)
    name = source_name(tmp_path, "holidays")
    path = write_manifest(tmp_path, "holidays.yaml", manifest(name, holidays_api))
    set_argv(monkeypatch, path)
    with pytest.raises(WarehouseError, match="DESTINATION__POSTGRES__CREDENTIALS"):
        main()
    keys = open_bucket().glob(f"{name}/public_holidays/*/*.parquet")
    assert len(keys) == 1
    assert read_rows(keys[0]) == ROWS
