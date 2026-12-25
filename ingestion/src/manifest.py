from collections.abc import Callable, Iterator
from functools import partial
from typing import TypedDict, cast

import yaml
from dlt.sources import DltResource, DltSource
from dlt.sources.filesystem import filesystem, read_csv
from dlt.sources.rest_api import rest_api_source
from dlt.sources.rest_api.typing import RESTAPIConfig

_FILESYSTEM_KEYS = {"bucket_url", "file_glob", "table_name", "primary_key"}


class ManifestError(Exception):
    pass


class _Metadata(TypedDict):
    name: str


class _FilesystemSpec(TypedDict):
    bucket_url: str
    file_glob: str
    table_name: str
    primary_key: object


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


def load_manifest(path: str) -> Source:
    with open(path, encoding="utf-8") as handle:
        doc = yaml.safe_load(handle)
    return _parse(doc, path)


def _parse(doc: object, path: str) -> Source:
    if not isinstance(doc, dict):
        raise ManifestError(f"{path}: expected a mapping, got {type(doc).__name__}")
    if _is_envelope(doc, "RestApi"):
        name = doc["metadata"]["name"]
        spec = doc["spec"]
        source = rest_api_source(spec)
        return Source(name, _rest_keys(source, name), partial(_read_rest, spec))
    if _is_envelope(doc, "Filesystem"):
        name = doc["metadata"]["name"]
        spec = _filesystem_spec(doc["spec"], path)
        table_name = spec["table_name"]
        return Source(
            name,
            {table_name: _as_key(spec["primary_key"], name)},
            partial(_read_filesystem, spec["bucket_url"], spec["file_glob"], table_name),
        )
    raise ManifestError(f"{path}: invalid manifest")


def _is_envelope(doc: dict[str, object], kind: str) -> bool:
    metadata = doc.get("metadata")
    spec = doc.get("spec")
    if isinstance(metadata, dict):
        name = metadata.get("name")
    else:
        name = None
    return (
        set(doc) <= {"apiVersion", "kind", "metadata", "spec"}
        and doc.get("apiVersion") == "ingestion.dataplatform/v1"
        and doc.get("kind") == kind
        and isinstance(metadata, dict)
        and set(metadata) <= _Metadata.__required_keys__
        and isinstance(name, str)
        and bool(name.strip())
        and isinstance(spec, dict)
    )


def _filesystem_spec(spec: object, path: str) -> _FilesystemSpec:
    if not isinstance(spec, dict):
        raise ManifestError(f"{path}: invalid manifest")
    if set(spec) != _FILESYSTEM_KEYS:
        raise ManifestError(f"{path}: invalid manifest")
    bucket_url = spec["bucket_url"]
    file_glob = spec["file_glob"]
    table_name = spec["table_name"]
    if not isinstance(bucket_url, str) or not bucket_url.strip():
        raise ManifestError(f"{path}: invalid manifest")
    if not isinstance(file_glob, str) or not file_glob.strip():
        raise ManifestError(f"{path}: invalid manifest")
    if not isinstance(table_name, str) or not table_name.strip():
        raise ManifestError(f"{path}: invalid manifest")
    return {
        "bucket_url": bucket_url,
        "file_glob": file_glob,
        "table_name": table_name,
        "primary_key": spec["primary_key"],
    }


def _rest_keys(source: DltSource, name: str) -> dict[str, list[str]]:
    keys: dict[str, list[str]] = {}
    for resource in source.resources.values():
        table_name = resource.table_name
        if not isinstance(table_name, str):
            raise ManifestError(f"{name}: expected a table name")
        keys[table_name] = _resource_key(resource, name)
    return keys


def _resource_key(resource: DltResource, name: str) -> list[str]:
    schema = resource.compute_table_schema()
    columns = schema.get("columns", {})
    key: list[str] = []
    for column_name, column in columns.items():
        if column.get("primary_key"):
            key.append(column_name)
    if not key:
        raise ManifestError(f"{name}: expected a primary key")
    return key


def _read_rest(spec: RESTAPIConfig) -> Iterator[tuple[str, list[dict]]]:
    source = rest_api_source(spec)
    for resource in source.resources.values():
        yield cast(str, resource.table_name), list(resource)


def _read_filesystem(
    bucket_url: str, file_glob: str, table_name: str
) -> Iterator[tuple[str, list[dict]]]:
    rows = filesystem(bucket_url=bucket_url, file_glob=file_glob) | read_csv()
    yield table_name, list(rows)


def _as_key(value: object, name: str) -> list[str]:
    if isinstance(value, str) and value:
        return [value]
    if isinstance(value, list) and value and all(isinstance(item, str) and item for item in value):
        return list(value)
    raise ManifestError(f"{name}: expected a primary key")
