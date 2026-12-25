from collections.abc import Callable, Iterator
from functools import partial
from typing import Annotated, Literal, cast

import gcsfs
import yaml
from dlt.sources import DltResource, DltSource
from dlt.sources.filesystem import filesystem, read_csv
from dlt.sources.rest_api import rest_api_source
from dlt.sources.rest_api.typing import RESTAPIConfig
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class ManifestError(Exception):
    pass


class _Metadata(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        str_min_length=1,
    )
    name: str


class _FilesystemSpec(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        str_min_length=1,
    )
    bucket_url: str
    file_glob: str
    table_name: str
    primary_key: list[str] = Field(min_length=1)


class _RestManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    apiVersion: Literal["ingestion.dataplatform/v1"]
    kind: Literal["RestApi"]
    metadata: _Metadata
    spec: dict[str, object]


class _FilesystemManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    apiVersion: Literal["ingestion.dataplatform/v1"]
    kind: Literal["Filesystem"]
    metadata: _Metadata
    spec: _FilesystemSpec


_Manifest = Annotated[_RestManifest | _FilesystemManifest, Field(discriminator="kind")]
_MANIFEST = TypeAdapter(_Manifest)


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
    manifest = _MANIFEST.validate_python(doc)
    if isinstance(manifest, _RestManifest):
        name = manifest.metadata.name
        spec = cast(RESTAPIConfig, manifest.spec)
        source = rest_api_source(spec)
        keys = _rest_keys(source, name)
        read = partial(_read_rest, spec)
        return Source(name, keys, read)
    spec = manifest.spec
    read = partial(_read_filesystem, spec.bucket_url, spec.file_glob, spec.table_name)
    return Source(
        name=manifest.metadata.name,
        keys={spec.table_name: spec.primary_key},
        read=read,
    )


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
    if bucket_url.startswith("gs://") or bucket_url.startswith("gcs://"):
        files = filesystem(
            bucket_url=bucket_url,
            file_glob=file_glob,
            credentials=gcsfs.GCSFileSystem(token="anon"),
        )
        rows = files | read_csv()
    else:
        rows = filesystem(bucket_url=bucket_url, file_glob=file_glob) | read_csv()
    yield table_name, list(rows)
