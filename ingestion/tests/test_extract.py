from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest
from dlt.common.exceptions import DltException
from dlt.sources.filesystem import FileItem

from extract import extract, list_extracted_files, read_extracted_rows
from manifest import load_manifest, open_source
from sources.source import Source

ROWS = [{"date": "2026-05-17", "local_name": "Syttende mai"}]


def write_manifest(tmp_path: Path, text: str) -> str:
    path = tmp_path / "holidays.yaml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def manifest(base_url: str) -> str:
    return f"""
apiVersion: ingestion.dataplatform/v1
kind: RestApi
metadata:
  name: holidays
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
        length = len(body)
        content_length = str(length)
        self.send_header("Content-Length", content_length)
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


def listed_files(source: Source) -> list[FileItem]:
    files = []
    for item in list_extracted_files(source.name):
        files.append(item)
    return files


def extracted_rows(item: FileItem) -> list[dict]:
    rows = []
    for row in read_extracted_rows(item):
        rows.append(row.data)
    return rows


def test_extracts_records_as_parquet(tmp_path: Path, holidays_api: str, s3_bucket: None) -> None:
    text = manifest(holidays_api)
    path = write_manifest(tmp_path, text)
    loaded = load_manifest(path)
    source = open_source(loaded)
    extract(source)
    files = listed_files(source)
    assert len(files) == 2
    assert extracted_rows(files[0]) == ROWS
    assert extracted_rows(files[1]) == ROWS


def test_second_extract_appends_new_files(
    tmp_path: Path, holidays_api: str, s3_bucket: None
) -> None:
    text = manifest(holidays_api)
    path = write_manifest(tmp_path, text)
    loaded = load_manifest(path)
    source = open_source(loaded)
    extract(source)
    first = []
    for file in listed_files(source):
        first.append(file["relative_path"])
    extract(source)
    keys = []
    for file in listed_files(source):
        keys.append(file["relative_path"])
    assert len(first) == 2
    assert len(keys) == 4
    assert set(first) < set(keys)


def test_fetch_failure_is_a_dlt_error(tmp_path: Path, missing_api: str, s3_bucket: None) -> None:
    text = manifest(missing_api)
    path = write_manifest(tmp_path, text)
    loaded = load_manifest(path)
    source = open_source(loaded)
    with pytest.raises(DltException):
        extract(source)
    assert listed_files(source) == []


def test_missing_bucket_url_is_a_dlt_error(
    tmp_path: Path, holidays_api: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    text = manifest(holidays_api)
    path = write_manifest(tmp_path, text)
    loaded = load_manifest(path)
    source = open_source(loaded)
    with pytest.raises(DltException):
        extract(source)
