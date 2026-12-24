import os

import dlt
from dlt.destinations import postgres

_CREDENTIALS = "DESTINATION__POSTGRES__CREDENTIALS"


class WarehouseError(Exception):
    pass


def write_dataset(pipeline_name: str, dataset_name: str, data: object) -> None:
    pipeline = _pipeline(pipeline_name, dataset_name)
    pipeline.sync_destination()
    pipeline.run(data)


def read_dataset(pipeline_name: str, dataset_name: str) -> dict[str, list[dict]]:
    pipeline = _pipeline(pipeline_name, dataset_name)
    pipeline.sync_destination()
    return _tables(pipeline)


def _pipeline(pipeline_name: str, dataset_name: str) -> dlt.Pipeline:
    credentials = os.environ.get(_CREDENTIALS, "").strip()
    if not credentials:
        raise WarehouseError(f"expected {_CREDENTIALS}")

    return dlt.pipeline(
        pipeline_name=pipeline_name,
        destination=postgres(credentials),
        dataset_name=dataset_name,
    )


def _tables(pipeline: dlt.Pipeline) -> dict[str, list[dict]]:
    dataset = pipeline.dataset()
    tables: dict[str, list[dict]] = {}

    for name in dataset.schema.data_table_names():
        table = dataset.table(name).arrow()
        rows = [] if table is None else table.to_pylist()
        stripped = []
        for row in rows:
            stripped.append(
                {key: value for key, value in row.items() if not key.startswith("_dlt")}
            )
        tables[name] = stripped

    return tables
