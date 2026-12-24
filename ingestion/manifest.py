from collections.abc import Iterator
from typing import Literal, TypedDict, TypeGuard

import yaml
from dlt.sources.rest_api import rest_api_source
from dlt.sources.rest_api.typing import RESTAPIConfig


class ManifestError(Exception):
    pass


class _Metadata(TypedDict):
    name: str


class _Manifest(TypedDict):
    apiVersion: Literal["ingestion.dataplatform/v1"]
    kind: Literal["RestApi"]
    metadata: _Metadata
    spec: RESTAPIConfig


class Source:
    def __init__(self, name: str, spec: RESTAPIConfig) -> None:
        self.name = name
        self._spec = spec
        self._keys = _keys(spec, name)

    def records(self) -> Iterator[tuple[str, list[dict]]]:
        source = rest_api_source(self._spec)

        for resource in source.resources.values():
            table_name = resource.table_name
            if not isinstance(table_name, str):
                raise ManifestError(f"{self.name}: expected a table name")
            yield table_name, list(resource)

    def key(self, table: str) -> list[str]:
        return list(self._keys[table])


def load_manifest(path: str) -> Source:
    with open(path, encoding="utf-8") as handle:
        doc = yaml.safe_load(handle)
    return _parse(doc, path)


def _parse(doc: object, path: str) -> Source:
    if not isinstance(doc, dict):
        raise ManifestError(f"{path}: expected a mapping, got {type(doc).__name__}")
    if not _is_manifest(doc):
        raise ManifestError(f"{path}: invalid manifest")

    rest_api_source(doc["spec"])
    return Source(name=doc["metadata"]["name"], spec=doc["spec"])


def _is_manifest(doc: dict[str, object]) -> TypeGuard[_Manifest]:
    metadata = doc.get("metadata")
    spec = doc.get("spec")
    name = metadata.get("name") if isinstance(metadata, dict) else None
    return (
        set(doc) <= _Manifest.__required_keys__
        and doc.get("apiVersion") == "ingestion.dataplatform/v1"
        and doc.get("kind") == "RestApi"
        and isinstance(metadata, dict)
        and set(metadata) <= _Metadata.__required_keys__
        and isinstance(name, str)
        and bool(name.strip())
        and isinstance(spec, dict)
    )


def _keys(spec: RESTAPIConfig, name: str) -> dict[str, list[str]]:
    defaults = spec.get("resource_defaults") or {}
    default_table = defaults.get("table_name")
    default_key = _as_key(defaults["primary_key"], name) if "primary_key" in defaults else None
    keys: dict[str, list[str]] = {}

    for resource in spec["resources"]:
        item: object = resource
        if isinstance(item, str):
            table = default_table or item
            key = default_key
        elif isinstance(item, dict):
            table = item.get("table_name") or default_table or item.get("name")
            key = _as_key(item["primary_key"], name) if "primary_key" in item else default_key
        else:
            table_name = getattr(item, "table_name", None)
            table = table_name if isinstance(table_name, str) else getattr(item, "name", None)
            table = table or default_table
            key = default_key
        if not isinstance(table, str) or not table or not key:
            raise ManifestError(f"{name}: expected a primary key")
        keys[table] = key

    return keys


def _as_key(value: object, name: str) -> list[str]:
    if isinstance(value, str) and value:
        return [value]
    if isinstance(value, list) and value and all(isinstance(item, str) and item for item in value):
        return list(value)
    raise ManifestError(f"{name}: expected a primary key")
