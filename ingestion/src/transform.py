import dlt
from dlt.sources import DltResource

from load import LoadedRow, loaded_tables
from sources.source import Source
from warehouse import write_dataset

VALID_FROM_COLUMN = "valid_from"
VALID_TO_COLUMN = "valid_to"
_PIPELINE_SUFFIX = "_transform"


def transform(source: Source) -> None:
    loaded = loaded_tables(source)
    if not loaded:
        return

    name = f"{source.name}{_PIPELINE_SUFFIX}"
    resources = _resources(source, loaded)
    write_dataset(name, name, resources)


def _resources(source: Source, loaded: dict[str, list[LoadedRow]]) -> list[DltResource]:
    resources: list[DltResource] = []

    for name, rows in loaded.items():
        primary_key = source.primary_key(name)
        current = _current_rows(rows, primary_key)
        resource = _resource(name, current, primary_key)
        resources.append(resource)

    return resources


def _current_rows(rows: list[LoadedRow], primary_key: list[str]) -> list[LoadedRow]:
    latest: dict[tuple[object, ...], LoadedRow] = {}

    for row in rows:
        key = tuple(row.values[column] for column in primary_key)
        current = latest.get(key)
        if current is None or row.loaded_at >= current.loaded_at:
            latest[key] = row

    values = latest.values()
    return list(values)


def _resource(name: str, rows: list[LoadedRow], primary_key: list[str]) -> DltResource:
    @dlt.resource(
        name=f"{name}_loaded",
        incremental=dlt.sources.incremental("loaded_at", range_start="open"),
        max_table_nesting=0,
    )
    def loaded() -> object:
        for row in rows:
            yield {"loaded_at": row.loaded_at, "values": row.values}

    @dlt.transformer(
        data_from=loaded,
        name=name,
        merge_key=primary_key,
        write_disposition={
            "disposition": "merge",
            "strategy": "scd2",
            "validity_column_names": [VALID_FROM_COLUMN, VALID_TO_COLUMN],
        },
        max_table_nesting=0,
    )
    def transformed(row: dict) -> object:
        yield row["values"]

    return transformed()
