from datetime import datetime
from zoneinfo import ZoneInfo

import dlt

from ingest.load import LOAD_TIMESTAMP_COLUMN, LoadError, loaded_tables
from ingest.manifest import Source
from ingest.warehouse import WarehouseError, write

TRANSFORM_TIMESTAMP_COLUMN = "transformed_at"
_PIPELINE_SUFFIX = "_transform"


class TransformError(Exception):
    pass


def transform(source: Source) -> None:
    try:
        loaded = loaded_tables(source)
        transformed_at = datetime.now(ZoneInfo("Europe/Oslo"))
        resources = _resources(source, loaded, transformed_at)
        name = f"{source.name}{_PIPELINE_SUFFIX}"
        write(name, name, resources)
    except LoadError as err:
        raise TransformError(f"{source.name}: {err}") from err
    except WarehouseError as err:
        raise TransformError(f"{source.name}: {err}") from err


def _resources(
    source: Source, loaded: dict[str, list[dict]], transformed_at: datetime
) -> list[object]:
    if not loaded:
        raise TransformError(f"{source.name}: no loaded tables")

    resources: list[object] = []
    for name, rows in loaded.items():
        primary_key = source.key(name)
        if not primary_key:
            raise TransformError(f"{source.name}: {name}: expected a primary key")
        resources.append(_resource(name, _stamp(rows, transformed_at), primary_key))
    return resources


def _stamp(rows: list[dict], transformed_at: datetime) -> list[dict]:
    return [{**row, TRANSFORM_TIMESTAMP_COLUMN: transformed_at} for row in rows]


def _resource(name: str, rows: list[dict], primary_key: list[str]) -> object:
    @dlt.resource(
        name=name,
        write_disposition="merge",
        primary_key=primary_key,
        columns={LOAD_TIMESTAMP_COLUMN: {"dedup_sort": "desc"}},
    )
    def transformed() -> object:
        yield rows

    return transformed()
