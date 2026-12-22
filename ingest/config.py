from typing import NamedTuple, TypedDict

import yaml
from dlt.common.exceptions import DictValidationException
from dlt.common.validation import validate_dict


class ConfigError(Exception):
    pass


class Source(TypedDict):
    type: str


class Load(TypedDict):
    table: str


class PipelineFile(TypedDict):
    name: str
    dataset: str
    source: Source
    load: Load


class Pipeline(NamedTuple):
    name: str
    dataset: str
    source_type: str
    table: str


def load(path: str) -> Pipeline:
    try:
        with open(path, encoding="utf-8") as handle:
            doc = yaml.safe_load(handle)
    except OSError as err:
        raise ConfigError(f"{path}: {err}") from err
    except yaml.YAMLError as err:
        raise ConfigError(f"{path}: not valid YAML: {err}") from err
    return _parse(doc, path)


def _parse(doc: object, path: str) -> Pipeline:
    if not isinstance(doc, dict):
        raise ConfigError(f"{path}: expected a mapping, got {type(doc).__name__}")
    try:
        validate_dict(PipelineFile, doc, path)
    except DictValidationException as err:
        raise ConfigError(str(err)) from err
    name = _text(doc["name"], path, "name")
    dataset = _text(doc["dataset"], path, "dataset")
    source_type = _text(doc["source"]["type"], path, "source.type")
    table = _text(doc["load"]["table"], path, "load.table")
    return Pipeline(name=name, dataset=dataset, source_type=source_type, table=table)


def _text(value: object, path: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{path}: {field}: expected a non-empty string")
    return value
