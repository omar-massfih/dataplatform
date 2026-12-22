from typing import Literal, NamedTuple, TypedDict

import yaml
from dlt.common.exceptions import DictValidationException
from dlt.common.validation import validate_dict
from dlt.sources.rest_api.typing import RESTAPIConfig

API_VERSION = "ingest.dataplatform/v1"
FORBIDDEN_SPEC_KEYS = {"write_disposition", "primary_key", "merge_key"}
SPEC_TYPES = {"RestApi": RESTAPIConfig}


class ConfigError(Exception):
    pass


class Metadata(TypedDict):
    name: str


class Manifest(TypedDict):
    apiVersion: str
    kind: str
    metadata: Metadata
    spec: dict


class Source(NamedTuple):
    name: str
    kind: Literal["RestApi"]
    spec: dict


def load(path: str) -> Source:
    try:
        with open(path, encoding="utf-8") as handle:
            doc = yaml.safe_load(handle)
    except OSError as err:
        raise ConfigError(f"{path}: {err}") from err
    except yaml.YAMLError as err:
        raise ConfigError(f"{path}: not valid YAML: {err}") from err
    return _parse(doc, path)


def _parse(doc: object, path: str) -> Source:
    if not isinstance(doc, dict):
        raise ConfigError(f"{path}: expected a mapping, got {type(doc).__name__}")
    try:
        validate_dict(Manifest, doc, path)
    except DictValidationException as err:
        raise ConfigError(str(err)) from err
    if doc["apiVersion"] != API_VERSION:
        raise ConfigError(f"{path}: apiVersion: expected {API_VERSION}")
    kind = doc["kind"]
    spec_type = SPEC_TYPES.get(kind)
    if spec_type is None:
        known = ", ".join(SPEC_TYPES)
        raise ConfigError(f"{path}: kind: unknown kind (have: {known})")
    name = _text(doc["metadata"]["name"], path, "metadata.name")
    spec = doc["spec"]
    if not isinstance(spec, dict):
        raise ConfigError(f"{path}: spec: expected a mapping, got {type(spec).__name__}")
    try:
        validate_dict(spec_type, spec, f"{path}/spec")
    except DictValidationException as err:
        raise ConfigError(str(err)) from err
    _reject_load_hints(spec, f"{path}/spec")
    return Source(name=name, kind=kind, spec=spec)


def _text(value: object, path: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{path}: {field}: expected a non-empty string")
    return value


def _reject_load_hints(value: object, path: str) -> None:
    if isinstance(value, dict):
        found = FORBIDDEN_SPEC_KEYS.intersection(value)
        if found:
            names = ", ".join(sorted(found))
            raise ConfigError(f"{path}: unexpected fields `{names}`")
        for child in value.values():
            _reject_load_hints(child, path)
    elif isinstance(value, list):
        for child in value:
            _reject_load_hints(child, path)
