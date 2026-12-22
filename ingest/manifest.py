from typing import Literal, NamedTuple, TypedDict

import yaml
from dlt.common.exceptions import DictValidationException
from dlt.common.validation import validate_dict
from dlt.sources.rest_api.typing import RESTAPIConfig


class ManifestError(Exception):
    pass


class Metadata(TypedDict):
    name: str


class Manifest(TypedDict):
    apiVersion: Literal["ingest.dataplatform/v1"]
    kind: Literal["RestApi"]
    metadata: Metadata
    spec: RESTAPIConfig


class Source(NamedTuple):
    name: str
    kind: Literal["RestApi"]
    spec: RESTAPIConfig


def load(path: str) -> Source:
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
        validate_dict(Manifest, doc, path)
    except DictValidationException as err:
        raise ManifestError(str(err)) from err
    name = doc["metadata"]["name"]
    if not name.strip():
        raise ManifestError(f"{path}: metadata.name: expected a non-empty string")
    return Source(name=name, kind=doc["kind"], spec=doc["spec"])
