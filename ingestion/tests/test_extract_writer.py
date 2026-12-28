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


def test_write_extracted_file_stores_rows_for_the_source_table(s3_bucket: None) -> None:
    write_extracted_file("holidays", "public_holidays", ROWS)
    files = listed_files("holidays")
    assert len(files) == 1
    assert extracted_rows(files[0]) == ROWS


def test_write_extracted_file_adds_no_columns(s3_bucket: None) -> None:
    write_extracted_file("holidays", "public_holidays", ROWS)
    files = listed_files("holidays")
    rows = extracted_rows(files[0])
    columns = []
    for column in rows[0]:
        columns.append(column)
    assert columns == ["date", "local_name"]


def test_second_write_extracted_file_appends_a_new_file(s3_bucket: None) -> None:
    write_extracted_file("holidays", "public_holidays", ROWS)
    write_extracted_file("holidays", "public_holidays", ROWS)
    files = listed_files("holidays")
    assert len(files) == 2
    assert extracted_rows(files[0]) == ROWS
    assert extracted_rows(files[1]) == ROWS


def test_missing_bucket_url_is_a_dlt_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DESTINATION__FILESYSTEM__BUCKET_URL", raising=False)
    with pytest.raises(DltException):
        write_extracted_file("holidays", "public_holidays", ROWS)
