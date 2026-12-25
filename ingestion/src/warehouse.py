import os

import dlt
from dlt.destinations import postgres
from dlt.sources import DltResource

_CREDENTIALS = "DESTINATION__POSTGRES__CREDENTIALS"


class WarehouseError(Exception):
    pass


def write_dataset(
    pipeline_name: str, dataset_name: str, data: DltResource | list[DltResource]
) -> None:
    pipeline = _pipeline(pipeline_name, dataset_name)
    pipeline.sync_destination()
    pipeline.run(data)


def read_dataset(pipeline_name: str, dataset_name: str) -> dict[str, list[dict]]:
    pipeline = _pipeline(pipeline_name, dataset_name)
    pipeline.sync_destination()
    dataset = pipeline.dataset()
    tables: dict[str, list[dict]] = {}

    for name in dataset.schema.data_table_names():
        tables[name] = _table_rows(dataset, name)

    return tables


def _pipeline(pipeline_name: str, dataset_name: str) -> dlt.Pipeline:
    credentials = os.environ.get(_CREDENTIALS, "").strip()
    if not credentials:
        raise WarehouseError(f"expected {_CREDENTIALS}")

    return dlt.pipeline(
        pipeline_name=pipeline_name,
        destination=postgres(credentials),
        dataset_name=dataset_name,
    )


def _table_rows(dataset: dlt.Dataset, name: str) -> list[dict]:
    table = dataset.table(name).arrow()
    if table is None:
        rows = []
    else:
        rows = table.to_pylist()

    stripped = []
    for row in rows:
        stripped.append({key: value for key, value in row.items() if not key.startswith("_dlt")})
    return stripped
