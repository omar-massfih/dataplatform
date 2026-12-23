from datetime import datetime
from zoneinfo import ZoneInfo

import dlt

from ingest.extract import EXTRACT_TIMESTAMP_COLUMN, ExtractError, extracted_tables
from ingest.manifest import Source
from ingest.warehouse import WarehouseError, write

LOAD_TIMESTAMP_COLUMN = "loaded_at"
_PIPELINE_SUFFIX = "_load"


class LoadError(Exception):
    pass


def load(source: Source) -> None:
    try:
        extracted = extracted_tables(source)
        loaded_at = datetime.now(ZoneInfo("Europe/Oslo"))
        resources = _resources(source, extracted, loaded_at)
        name = f"{source.name}{_PIPELINE_SUFFIX}"
        write(name, name, resources)
    except ExtractError as err:
        raise LoadError(f"{source.name}: {err}") from err
    except WarehouseError as err:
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
