from datetime import datetime
from typing import NamedTuple

from ingest.manifest import Source
from ingest.raw.reader import raw_files, read_raw_file
from ingest.raw.writer import write_raw_file


class ExtractedFile(NamedTuple):
    key: str
    table: str
    modified_at: datetime
    rows: list[dict]


def extract(source: Source) -> None:
    for table, rows in source.records():
        write_raw_file(source.name, table, rows)


def extracted_files(source: Source) -> list[ExtractedFile]:
    files = []
    for raw_file in raw_files(source.name):
        files.append(
            ExtractedFile(
                raw_file.key,
                raw_file.table,
                raw_file.modified_at,
                raw_file.rows,
            )
        )
    return files


def read_extracted_file(key: str) -> ExtractedFile:
    raw_file = read_raw_file(key)
    return ExtractedFile(
        raw_file.key,
        raw_file.table,
        raw_file.modified_at,
        raw_file.rows,
    )
