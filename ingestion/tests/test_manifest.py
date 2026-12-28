from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest
import yaml
from dlt.common.exceptions import DltException
from pydantic import ValidationError

from manifest import load_manifest, open_source

VALID = """
apiVersion: ingestion.dataplatform/v1
kind: RestApi
metadata:
  name: holidays
spec:
  client:
    base_url: https://date.nager.at/api/v3/
  resource_defaults:
    primary_key: [date, local_name]
  resources:
    - name: public_holidays
      endpoint:
        path: PublicHolidays/2026/NO
"""


def write_manifest(tmp_path: Path, text: str) -> str:
    path = tmp_path / "holidays.yaml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_load_manifest_returns_a_source(tmp_path: Path) -> None:
    path = write_manifest(tmp_path, VALID)
    manifest = load_manifest(path)
    source = open_source(manifest)
    assert source.name == "holidays"


def test_key_reads_resource_primary_key(tmp_path: Path) -> None:
    text = VALID.replace(
        "        path: PublicHolidays/2026/NO\n",
        "        path: PublicHolidays/2026/NO\n      primary_key: [date]\n",
    )
    path = write_manifest(tmp_path, text)
    manifest = load_manifest(path)
    source = open_source(manifest)
    assert source.primary_key("public_holidays") == ["date"]


def test_missing_primary_key_is_a_validation_error(tmp_path: Path) -> None:
    text = VALID.replace("  resource_defaults:\n    primary_key: [date, local_name]\n", "")
    with pytest.raises(ValidationError):
        path = write_manifest(tmp_path, text)
        load_manifest(path)


def test_missing_file_is_an_os_error(tmp_path: Path) -> None:
    path = str(tmp_path / "missing.yaml")
    with pytest.raises(OSError, match="missing.yaml"):
        load_manifest(path)


def test_invalid_yaml_is_a_yaml_error(tmp_path: Path) -> None:
    path = write_manifest(tmp_path, "kind: [unterminated\n")
    with pytest.raises(yaml.YAMLError):
        load_manifest(path)


def test_non_mapping_is_a_validation_error(tmp_path: Path) -> None:
    path = write_manifest(tmp_path, "- holidays\n")
    with pytest.raises(ValidationError):
        load_manifest(path)


@pytest.mark.parametrize(
    "text",
    [
        VALID.replace("apiVersion: ingestion.dataplatform/v1\n", ""),
        VALID.replace("kind: RestApi\n", ""),
        VALID.replace("metadata:\n  name: holidays\n", ""),
        VALID.replace("  name: holidays\n", ""),
        VALID.replace(
            "spec:\n  client:\n    base_url: https://date.nager.at/api/v3/\n"
            "  resource_defaults:\n    primary_key: [date, local_name]\n"
            "  resources:\n    - name: public_holidays\n      endpoint:\n"
            "        path: PublicHolidays/2026/NO\n",
            "",
        ),
    ],
)
def test_missing_required_fields_are_validation_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValidationError):
        path = write_manifest(tmp_path, text)
        load_manifest(path)


@pytest.mark.parametrize(
    "text",
    [
        VALID.replace("    base_url: https://date.nager.at/api/v3/\n", ""),
        VALID.replace(
            "  resource_defaults:\n    primary_key: [date, local_name]\n"
            "  resources:\n    - name: public_holidays\n      endpoint:\n"
            "        path: PublicHolidays/2026/NO\n",
            "",
        ),
    ],
)
def test_invalid_spec_is_a_validation_error(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValidationError):
        path = write_manifest(tmp_path, text)
        load_manifest(path)


@pytest.mark.parametrize(
    "text",
    [
        VALID + "write_disposition: merge\n",
        VALID + "primary_key: [date]\n",
        VALID + "merge_key: [date]\n",
        VALID + "schedule: '0 5 * * *'\n",
    ],
)
def test_unknown_keys_are_validation_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValidationError):
        path = write_manifest(tmp_path, text)
        load_manifest(path)


def test_dlt_resource_hints_in_spec_are_accepted(tmp_path: Path) -> None:
    text = VALID.replace(
        "        path: PublicHolidays/2026/NO\n",
        "        path: PublicHolidays/2026/NO\n"
        "      write_disposition: append\n"
        "      primary_key: [date]\n",
    )
    path = write_manifest(tmp_path, text)
    manifest = load_manifest(path)
    source = open_source(manifest)
    assert source.name == "holidays"


@pytest.mark.parametrize(
    "text",
    [
        VALID.replace("apiVersion: ingestion.dataplatform/v1", "apiVersion: v1"),
        VALID.replace("kind: RestApi", "kind: Sql"),
        VALID.replace("name: holidays", "name: ''"),
        VALID.replace("name: holidays", "name: 1"),
        VALID.replace(
            "spec:\n  client:\n    base_url: https://date.nager.at/api/v3/\n"
            "  resource_defaults:\n    primary_key: [date, local_name]\n"
            "  resources:\n    - name: public_holidays\n      endpoint:\n"
            "        path: PublicHolidays/2026/NO\n",
            "spec: holidays\n",
        ),
    ],
)
def test_invalid_field_values_are_validation_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValidationError):
        path = write_manifest(tmp_path, text)
        load_manifest(path)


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


def test_records_yields_table_rows(tmp_path: Path, holidays_api: str) -> None:
    text = VALID.replace("https://date.nager.at/api/v3/", holidays_api)
    path = write_manifest(tmp_path, text)
    manifest = load_manifest(path)
    source = open_source(manifest)
    yielded = source.records_by_table()
    records = list(yielded)
    assert records == [("public_holidays", [{"date": "2026-05-17", "localName": "Syttende mai"}])]


def test_records_keeps_shared_table_name(tmp_path: Path, holidays_api: str) -> None:
    text = f"""
apiVersion: ingestion.dataplatform/v1
kind: RestApi
metadata:
  name: holidays
spec:
  client:
    base_url: {holidays_api}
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
    path = write_manifest(tmp_path, text)
    manifest = load_manifest(path)
    source = open_source(manifest)
    rows = [{"date": "2026-05-17", "localName": "Syttende mai"}]
    yielded = source.records_by_table()
    records = list(yielded)
    assert records == [
        ("public_holidays", rows),
        ("public_holidays", rows),
    ]


def test_records_fetch_failure_is_a_dlt_error(tmp_path: Path, missing_api: str) -> None:
    text = VALID.replace("https://date.nager.at/api/v3/", missing_api)
    path = write_manifest(tmp_path, text)
    manifest = load_manifest(path)
    source = open_source(manifest)
    with pytest.raises(DltException):
        records = source.records_by_table()
        list(records)


def filesystem_manifest(bucket_url: str) -> str:
    return f"""
apiVersion: ingestion.dataplatform/v1
kind: Filesystem
metadata:
  name: trips
spec:
  bucket_url: {bucket_url}
  file_glob: 202[5-6]/*.csv
  table_name: trips
  primary_key: [started_at, start_station_id, end_station_id]
"""


def write_csv(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_load_filesystem_manifest_returns_a_source(tmp_path: Path) -> None:
    bucket_url = tmp_path.as_uri()
    text = filesystem_manifest(bucket_url)
    path = write_manifest(tmp_path, text)
    manifest = load_manifest(path)
    source = open_source(manifest)
    assert source.name == "trips"
    assert source.primary_key("trips") == ["started_at", "start_station_id", "end_station_id"]


@pytest.mark.parametrize(
    "text",
    [
        filesystem_manifest("file:///trips").replace("  table_name: trips\n", ""),
        filesystem_manifest("file:///trips").replace(
            "  primary_key: [started_at, start_station_id, end_station_id]\n",
            "",
        ),
        filesystem_manifest("file:///trips") + "  reader: csv\n",
    ],
)
def test_invalid_filesystem_spec_is_a_validation_error(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValidationError):
        path = write_manifest(tmp_path, text)
        load_manifest(path)


def test_missing_filesystem_bucket_url_is_a_validation_error(tmp_path: Path) -> None:
    text = filesystem_manifest("file:///trips").replace("  bucket_url: file:///trips\n", "")
    with pytest.raises(ValidationError):
        path = write_manifest(tmp_path, text)
        load_manifest(path)


def test_missing_filesystem_file_glob_is_a_validation_error(tmp_path: Path) -> None:
    text = filesystem_manifest("file:///trips").replace("  file_glob: 202[5-6]/*.csv\n", "")
    with pytest.raises(ValidationError):
        path = write_manifest(tmp_path, text)
        load_manifest(path)


def test_filesystem_records_yields_csv_rows(tmp_path: Path) -> None:
    files = tmp_path / "files"
    write_csv(
        files / "2026" / "01.csv",
        "started_at,start_station_id,end_station_id\n2026-01-01 00:00:00.000,1,2\n",
    )
    write_csv(
        files / "2024" / "01.csv",
        "started_at,start_station_id,end_station_id\n2024-01-01 00:00:00.000,3,4\n",
    )
    bucket_url = files.as_uri()
    text = filesystem_manifest(bucket_url)
    path = write_manifest(tmp_path, text)
    manifest = load_manifest(path)
    source = open_source(manifest)
    yielded = source.records_by_table()
    records = list(yielded)
    assert records == [
        (
            "trips",
            [
                {
                    "started_at": "2026-01-01 00:00:00.000",
                    "start_station_id": 1,
                    "end_station_id": 2,
                }
            ],
        )
    ]


def test_filesystem_records_reads_matching_csv_files(tmp_path: Path) -> None:
    files = tmp_path / "files"
    write_csv(
        files / "2025" / "12.csv",
        "started_at,start_station_id,end_station_id\n2025-12-01 00:00:00.000,1,2\n",
    )
    write_csv(
        files / "2026" / "01.csv",
        "started_at,start_station_id,end_station_id\n2026-01-01 00:00:00.000,3,4\n",
    )
    bucket_url = files.as_uri()
    text = filesystem_manifest(bucket_url)
    path = write_manifest(tmp_path, text)
    manifest = load_manifest(path)
    source = open_source(manifest)
    yielded = source.records_by_table()
    records = list(yielded)
    assert len(records) == 1
    assert records[0][0] == "trips"
    station_ids = []
    for row in records[0][1]:
        station_ids.append(row["start_station_id"])
    assert sorted(station_ids) == [1, 3]


def test_filesystem_records_keep_empty_description_as_string(tmp_path: Path) -> None:
    files = tmp_path / "files"
    write_csv(
        files / "2026" / "01.csv",
        "started_at,start_station_id,end_station_id,start_station_description\n"
        "2026-01-01 00:00:00.000,1,2,Majorstuen\n"
        "2026-01-02 00:00:00.000,3,4,\n",
    )
    bucket_url = files.as_uri()
    text = filesystem_manifest(bucket_url)
    path = write_manifest(tmp_path, text)
    manifest = load_manifest(path)
    source = open_source(manifest)
    yielded = source.records_by_table()
    records = list(yielded)
    descriptions = []
    for row in records[0][1]:
        descriptions.append(row["start_station_description"])
    assert descriptions == ["Majorstuen", ""]
