from collections.abc import Callable, Iterator
from functools import partial
from typing import cast

import gcsfs
from dlt.sources.filesystem import filesystem, read_csv
from dlt.sources.rest_api import rest_api_source
from dlt.sources.rest_api.typing import RESTAPIConfig


class Source:
    def __init__(
        self,
        name: str,
        keys: dict[str, list[str]],
        read: Callable[[], Iterator[tuple[str, list[dict]]]],
    ) -> None:
        self.name = name
        self._keys = keys
        self._read = read

    def records(self) -> Iterator[tuple[str, list[dict]]]:
        return self._read()

    def key(self, table: str) -> list[str]:
        return list(self._keys[table])


def open_rest_source(name: str, spec: RESTAPIConfig, keys: dict[str, list[str]]) -> Source:
    read = partial(_read_rest, spec)
    return Source(name, keys, read)


def open_filesystem_source(
    name: str,
    bucket_url: str,
    file_glob: str,
    table_name: str,
    primary_key: list[str],
) -> Source:
    read = partial(_read_filesystem, bucket_url, file_glob, table_name)
    return Source(
        name=name,
        keys={table_name: primary_key},
        read=read,
    )


def _read_rest(spec: RESTAPIConfig) -> Iterator[tuple[str, list[dict]]]:
    source = rest_api_source(spec)
    for resource in source.resources.values():
        table_name = cast(str, resource.table_name)
        rows = list(resource)
        yield table_name, rows


def _read_filesystem(
    bucket_url: str, file_glob: str, table_name: str
) -> Iterator[tuple[str, list[dict]]]:
    if bucket_url.startswith("gs://") or bucket_url.startswith("gcs://"):
        files = filesystem(
            bucket_url=bucket_url,
            file_glob=file_glob,
            credentials=gcsfs.GCSFileSystem(token="anon"),
        )
        rows = files | read_csv(keep_default_na=False)
    else:
        files = filesystem(bucket_url=bucket_url, file_glob=file_glob)
        rows = files | read_csv(keep_default_na=False)
    records = list(rows)
    yield table_name, records
