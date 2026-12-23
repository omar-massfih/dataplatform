import os
from datetime import datetime
from zoneinfo import ZoneInfo

import dlt
from dlt.common.exceptions import DltException
from dlt.destinations import postgres

from ingest.extract import EXTRACT_TIMESTAMP_COLUMN, ExtractError, tables
from ingest.manifest import Source

_CREDENTIALS = "DESTINATION__POSTGRES__CREDENTIALS"
LOAD_TIMESTAMP_COLUMN = "loaded_at"


class LoadError(Exception):
    pass


def load(source: Source) -> None:
    credentials = os.environ.get(_CREDENTIALS, "").strip()
    if not credentials:
        raise LoadError(f"expected {_CREDENTIALS}")

    pipeline = dlt.pipeline(
        pipeline_name=f"{source.name}_load",
        destination=postgres(credentials),
        dataset_name=f"{source.name}_load",
    )
    try:
        extracted = tables(source)
        pipeline.sync_destination()
        loaded_at = datetime.now(ZoneInfo("Europe/Oslo"))
        pipeline.run(_resources(source, extracted, loaded_at))
    except ExtractError as err:
        raise LoadError(f"{source.name}: {err}") from err
    except DltException as err:
        raise LoadError(f"{source.name}: {err}") from err


def _resources(
    source: Source, extracted: dict[str, list[dict]], loaded_at: datetime
) -> list[object]:
    if not extracted:
        raise LoadError(f"{source.name}: no extracted tables")

    resources: list[object] = []
    for name, rows in extracted.items():
        primary_key = source.key(name)
        if not primary_key:
            raise LoadError(f"{source.name}: {name}: expected a primary key")
        resources.append(_resource(name, _stamp(rows, loaded_at), primary_key))
    return resources


def _stamp(rows: list[dict], loaded_at: datetime) -> list[dict]:
    return [{**row, LOAD_TIMESTAMP_COLUMN: loaded_at} for row in rows]


def _resource(name: str, rows: list[dict], primary_key: list[str]) -> object:
    @dlt.resource(
        name=name,
        write_disposition="merge",
        primary_key=primary_key,
        columns={EXTRACT_TIMESTAMP_COLUMN: {"dedup_sort": "desc"}},
    )
    def loaded() -> object:
        yield rows

    return loaded()
