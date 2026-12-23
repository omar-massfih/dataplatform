import os
from datetime import datetime
from zoneinfo import ZoneInfo

import dlt
from dlt.common.exceptions import DltException
from dlt.destinations import postgres

from ingest.landing.reader import LandedFile, landed_files, read_file
from ingest.manifest import Source

_CREDENTIALS = "DESTINATION__POSTGRES__CREDENTIALS"
EXTRACT_TIMESTAMP_COLUMN = "extracted_at"


class ExtractError(Exception):
    pass


def extract(source: Source) -> None:
    credentials = os.environ.get(_CREDENTIALS, "").strip()
    if not credentials:
        raise ExtractError(f"expected {_CREDENTIALS}")

    files = landed_files(source.name)
    if not files:
        raise ExtractError(f"{source.name}: no landed files")

    pipeline = _pipeline(source, credentials)
    try:
        pipeline.sync_destination()
        extracted_at = datetime.now(ZoneInfo("Europe/Oslo"))
        pipeline.run(_rows(files, extracted_at))
    except DltException as err:
        raise ExtractError(f"{source.name}: {err}") from err


def tables(source: Source) -> dict[str, list[dict]]:
    credentials = os.environ.get(_CREDENTIALS, "").strip()
    if not credentials:
        raise ExtractError(f"expected {_CREDENTIALS}")

    pipeline = _pipeline(source, credentials)
    try:
        pipeline.sync_destination()
        dataset = pipeline.dataset()
        extracted: dict[str, list[dict]] = {}

        for name in dataset.schema.data_table_names():
            table = dataset.table(name).arrow()
            rows = [] if table is None else table.to_pylist()
            cleaned = [
                {key: value for key, value in row.items() if not key.startswith("_dlt")}
                for row in rows
            ]

            if cleaned and EXTRACT_TIMESTAMP_COLUMN not in cleaned[0]:
                raise ExtractError(f"{name}: expected {EXTRACT_TIMESTAMP_COLUMN}")
            extracted[name] = cleaned

        return extracted
    except DltException as err:
        raise ExtractError(f"{source.name}: {err}") from err


def _pipeline(source: Source, credentials: str) -> object:
    return dlt.pipeline(
        pipeline_name=f"{source.name}_extract",
        destination=postgres(credentials),
        dataset_name=source.name,
    )


def _rows(files: list[LandedFile], extracted_at: datetime) -> object:
    @dlt.resource(
        name="landed_files",
        primary_key="key",
        incremental=dlt.sources.incremental("modified_at"),
    )
    def landed_files() -> object:
        for landed_file in files:
            yield {
                "key": landed_file.key,
                "table": landed_file.table,
                "modified_at": landed_file.modified_at,
            }

    @dlt.transformer(data_from=landed_files, name="rows", write_disposition="append")
    def rows(item: dict) -> object:
        landed_file = read_file(item["key"])

        for row in _stamp(landed_file.rows, extracted_at):
            yield dlt.mark.with_table_name(row, landed_file.table)

    return rows()


def _stamp(rows: list[dict], extracted_at: datetime) -> list[dict]:
    return [{**row, EXTRACT_TIMESTAMP_COLUMN: extracted_at} for row in rows]
