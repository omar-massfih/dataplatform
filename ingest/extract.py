from datetime import datetime
from typing import NamedTuple

from ingest.bucket import BucketError
from ingest.manifest import ManifestError, Source
from ingest.raw.reader import ReadRawError, raw_files, read_raw_file
from ingest.raw.writer import write_raw_file


class ExtractError(Exception):
    pass


class ExtractedFile(NamedTuple):
    key: str
    table: str
    modified_at: datetime
    rows: list[dict]


def extract(source: Source) -> None:
    try:
        for table, rows in source.records():
            write_raw_file(source.name, table, rows)
    except (ManifestError, BucketError) as err:
        raise ExtractError(f"{source.name}: {err}") from err


def extracted_files(source: Source) -> list[ExtractedFile]:
    try:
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
    except (BucketError, ReadRawError) as err:
        raise ExtractError(f"{source.name}: {err}") from err


def read_extracted_file(key: str) -> ExtractedFile:
    try:
        raw_file = read_raw_file(key)
        return ExtractedFile(
            raw_file.key,
            raw_file.table,
            raw_file.modified_at,
            raw_file.rows,
        )
    except (BucketError, ReadRawError) as err:
        raise ExtractError(f"{key}: {err}") from err
