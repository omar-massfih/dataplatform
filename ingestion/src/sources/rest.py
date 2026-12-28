from collections.abc import Iterator
from typing import cast

from dlt.sources.rest_api import rest_api_source
from dlt.sources.rest_api.typing import RESTAPIConfig


class RestSource:
    def __init__(self, name: str, spec: RESTAPIConfig, keys: dict[str, list[str]]) -> None:
        self.name = name
        self._spec = spec
        self._keys = keys

    def records_by_table(self) -> Iterator[tuple[str, list[dict]]]:
        source = rest_api_source(self._spec)
        for resource in source.resources.values():
            table_name = cast(str, resource.table_name)
            rows = list(resource)
            yield table_name, rows

    def primary_key(self, table: str) -> list[str]:
        return list(self._keys[table])
