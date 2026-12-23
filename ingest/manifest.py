from collections.abc import Iterator
from typing import Literal, TypedDict

import yaml
from dlt.common.exceptions import DictValidationException, DltException
from dlt.common.validation import validate_dict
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
                yield resource.table_name, list(resource)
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

    try:
        validate_dict(_Manifest, doc, path)
    except DictValidationException as err:
        raise ManifestError(str(err)) from err

    name = doc["metadata"]["name"]
    if not name.strip():
        raise ManifestError(f"{path}: metadata.name: expected a non-empty string")
    return Source(name=name, spec=doc["spec"])


def _keys(spec: RESTAPIConfig) -> dict[str, list[str]]:
    defaults = spec.get("resource_defaults") or {}
    default_table = defaults.get("table_name")
    default_key = _as_key(defaults.get("primary_key"))
    keys: dict[str, list[str]] = {}

    for resource in spec["resources"]:
        if isinstance(resource, str):
            table = default_table or resource
            key = default_key
        else:
            table = resource.get("table_name") or default_table or resource.get("name")
            key = _as_key(resource.get("primary_key")) or default_key
        if isinstance(table, str) and table and key:
            keys[table] = key

    return keys


def _as_key(value: object) -> list[str]:
    if isinstance(value, str) and value:
        return [value]
    if isinstance(value, list) and value and all(isinstance(item, str) and item for item in value):
        return list(value)
    return []
