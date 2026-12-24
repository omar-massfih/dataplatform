import dlt

from ingest.load import LOAD_TIMESTAMP_COLUMN, LoadError, loaded_tables
from ingest.manifest import Source
from ingest.warehouse import WarehouseError, write_dataset

VALID_FROM_COLUMN = "valid_from"
VALID_TO_COLUMN = "valid_to"
_PIPELINE_SUFFIX = "_transform"


class TransformError(Exception):
    pass


def transform(source: Source) -> None:
    try:
        loaded = loaded_tables(source)
        if not loaded:
            raise TransformError(f"{source.name}: no loaded tables")

        name = f"{source.name}{_PIPELINE_SUFFIX}"
        write_dataset(name, name, _resources(source, loaded))
    except LoadError as err:
        raise TransformError(f"{source.name}: {err}") from err
    except WarehouseError as err:
        raise TransformError(f"{source.name}: {err}") from err


def _resources(source: Source, loaded: dict[str, list[dict]]) -> list[object]:
    resources: list[object] = []

    for name, rows in loaded.items():
        primary_key = source.key(name)
        if not primary_key:
            raise TransformError(f"{source.name}: {name}: expected a primary key")
        resources.append(_resource(name, _current_rows(rows, primary_key), primary_key))

    return resources


def _current_rows(rows: list[dict], primary_key: list[str]) -> list[dict]:
    latest: dict[tuple[object, ...], dict] = {}

    for row in rows:
        key = tuple(row[column] for column in primary_key)
        current = latest.get(key)
        if current is None or row[LOAD_TIMESTAMP_COLUMN] >= current[LOAD_TIMESTAMP_COLUMN]:
            latest[key] = row

    return list(latest.values())


def _resource(name: str, rows: list[dict], primary_key: list[str]) -> object:
    @dlt.resource(
        name=f"{name}_loaded",
        incremental=dlt.sources.incremental(LOAD_TIMESTAMP_COLUMN, range_start="open"),
    )
    def loaded() -> object:
        yield from rows

    @dlt.transformer(
        data_from=loaded,
        name=name,
        merge_key=primary_key,
        write_disposition={
            "disposition": "merge",
            "strategy": "scd2",
            "validity_column_names": [VALID_FROM_COLUMN, VALID_TO_COLUMN],
        },
    )
    def transformed(row: dict) -> object:
        yield {key: value for key, value in row.items() if key != LOAD_TIMESTAMP_COLUMN}

    return transformed()
