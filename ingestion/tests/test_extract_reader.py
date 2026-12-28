import pytest
from dlt.common.exceptions import DltException
from dlt.sources.filesystem import FileItem

from extract import list_extracted_files, read_extracted_rows, write_extracted_file

ROWS = [
    {"date": "2026-05-17", "local_name": "Syttende mai"},
    {"date": "2026-05-17", "local_name": "Grunnlovsdag"},
]


def listed_files(source: str) -> list[FileItem]:
    files = []
    for item in list_extracted_files(source):
        files.append(item)
    return files


def extracted_rows(item: FileItem) -> list[dict]:
    rows = []
    for row in read_extracted_rows(item):
        rows.append(row.data)
    return rows


def test_read_extracted_rows_returns_extracted_rows(s3_bucket: None) -> None:
    write_extracted_file("holidays", "public_holidays", ROWS)
    files = listed_files("holidays")
    assert len(files) == 1
    assert extracted_rows(files[0]) == ROWS
    assert files[0]["modification_date"].tzinfo is not None


def test_list_extracted_files_returns_file_items(s3_bucket: None) -> None:
    write_extracted_file("holidays", "public_holidays", ROWS)
    files = listed_files("holidays")
    assert len(files) == 1
    assert files[0]["modification_date"].tzinfo is not None


def test_read_extracted_rows_returns_each_extracted_file(s3_bucket: None) -> None:
    write_extracted_file("holidays", "public_holidays", ROWS)
    write_extracted_file("holidays", "public_holidays", ROWS)
    files = listed_files("holidays")
    assert len(files) == 2
    assert all(extracted_rows(file) == ROWS for file in files)


def test_list_extracted_files_returns_no_files_when_bucket_is_empty(s3_bucket: None) -> None:
    assert listed_files("holidays") == []


def test_missing_bucket_url_is_a_dlt_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    with pytest.raises(DltException):
        listed_files("holidays")
