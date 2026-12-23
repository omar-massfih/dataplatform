from collections.abc import Iterator
from typing import Literal, TypedDict, TypeGuard

import yaml
from dlt.common.exceptions import DltException
from dlt.sources.rest_api import rest_api_source
from dlt.sources.rest_api.typing import RESTAPIConfig


class ManifestError(Exception):
    pass


class _Metadata(TypedDict):
    name: str


class _Manifest(TypedDict):
    apiVersion: Literal["ingest.dataplatform/v1"]
    kind: Literal["RestApi"]
    metadata: _Metadata
    spec: RESTAPIConfig


class Source:
    def __init__(self, name: str, spec: RESTAPIConfig) -> None:
        self.name = name
        self._spec = spec
        self._keys = _keys(spec)

    def records(self) -> Iterator[tuple[str, list[dict]]]:
        try:
            source = rest_api_source(self._spec)

            for resource in source.resources.values():
                table_name = resource.table_name
                if not isinstance(table_name, str):
                    raise ManifestError(f"{self.name}: expected a table name")
                yield table_name, list(resource)
        except DltException as err:
            raise ManifestError(f"{self.name}: {err}") from err

    def key(self, table: str) -> list[str]:
        return list(self._keys.get(table, []))


def load_manifest(path: str) -> Source:
    try:
        with open(path, encoding="utf-8") as handle:
            doc = yaml.safe_load(handle)
    except OSError as err:
        raise ManifestError(f"{path}: {err}") from err
    except yaml.YAMLError as err:
        raise ManifestError(f"{path}: not valid YAML: {err}") from err
    return _parse(doc, path)


def _parse(doc: object, path: str) -> Source:
    if not isinstance(doc, dict):
        raise ManifestError(f"{path}: expected a mapping, got {type(doc).__name__}")
    if not _is_manifest(doc):
        raise ManifestError(f"{path}: invalid manifest")

    try:
        rest_api_source(doc["spec"])
    except DltException as err:
        raise ManifestError(str(err)) from err

    return Source(name=doc["metadata"]["name"], spec=doc["spec"])


def _is_manifest(doc: dict[str, object]) -> TypeGuard[_Manifest]:
    metadata = doc.get("metadata")
    spec = doc.get("spec")
    name = metadata.get("name") if isinstance(metadata, dict) else None
    return (
        set(doc) <= _Manifest.__required_keys__
        and doc.get("apiVersion") == "ingest.dataplatform/v1"
        and doc.get("kind") == "RestApi"
        and isinstance(metadata, dict)
        and set(metadata) <= _Metadata.__required_keys__
        and isinstance(name, str)
        and bool(name.strip())
        and isinstance(spec, dict)
    )


def _keys(spec: RESTAPIConfig) -> dict[str, list[str]]:
    defaults = spec.get("resource_defaults") or {}
    default_table = defaults.get("table_name")
    default_key = _as_key(defaults.get("primary_key"))
    keys: dict[str, list[str]] = {}

    for resource in spec["resources"]:
        item: object = resource
        if isinstance(item, str):
            table = default_table or item
            key = default_key
        elif isinstance(item, dict):
            table = item.get("table_name") or default_table or item.get("name")
            key = _as_key(item.get("primary_key")) or default_key
        else:
            table_name = getattr(item, "table_name", None)
            table = table_name if isinstance(table_name, str) else getattr(item, "name", None)
            table = table or default_table
            key = default_key
        if isinstance(table, str) and table and key:
            keys[table] = key

    return keys


def _as_key(value: object) -> list[str]:
    if isinstance(value, str) and value:
        return [value]
    if isinstance(value, list) and value and all(isinstance(item, str) and item for item in value):
        return list(value)
    return []
