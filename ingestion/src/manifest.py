from typing import Annotated, Literal, Self, cast

import yaml
from dlt.sources.rest_api.typing import RESTAPIConfig
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from sources.filesystem import FilesystemSource
from sources.rest import RestSource
from sources.source import Source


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


class _RestClient(BaseModel):
    model_config = ConfigDict(
        extra="allow",
        str_strip_whitespace=True,
        str_min_length=1,
    )
    base_url: str


class _RestDefaults(BaseModel):
    model_config = ConfigDict(extra="allow")
    table_name: str | None = None
    primary_key: str | list[str] | None = None


class _RestResource(BaseModel):
    model_config = ConfigDict(
        extra="allow",
        str_strip_whitespace=True,
        str_min_length=1,
    )
    name: str
    endpoint: str | dict[str, object] | None = None
    table_name: str | None = None
    primary_key: str | list[str] | None = None


class _RestSpec(BaseModel):
    model_config = ConfigDict(extra="allow")
    client: _RestClient
    resources: list[_RestResource | str] = Field(min_length=1)
    resource_defaults: _RestDefaults | None = None

    @field_validator("resources")
    @classmethod
    def strip_resource_names(
        cls, resources: list[_RestResource | str]
    ) -> list[_RestResource | str]:
        cleaned: list[_RestResource | str] = []
        for resource in resources:
            if not isinstance(resource, str):
                cleaned.append(resource)
                continue
            name = resource.strip()
            if not name:
                raise ValueError("expected a resource name")
            cleaned.append(name)
        return cleaned

    @model_validator(mode="after")
    def require_table_keys(self) -> Self:
        self.table_keys()
        return self

    def table_keys(self) -> dict[str, list[str]]:
        keys: dict[str, list[str]] = {}
        for resource in self.resources:
            table_name = self._table_name(resource)
            keys[table_name] = self._primary_key(resource)
        return keys

    def _table_name(self, resource: _RestResource | str) -> str:
        if isinstance(resource, str):
            return resource
        if resource.table_name:
            return resource.table_name
        if self.resource_defaults and self.resource_defaults.table_name:
            return self.resource_defaults.table_name
        return resource.name

    def _primary_key(self, resource: _RestResource | str) -> list[str]:
        primary_key = None
        if not isinstance(resource, str):
            primary_key = resource.primary_key
        if primary_key is None and self.resource_defaults:
            primary_key = self.resource_defaults.primary_key
        if primary_key is None:
            raise ValueError("expected a primary key")
        if isinstance(primary_key, str):
            return self._single_key(primary_key)
        if not primary_key:
            raise ValueError("expected a primary key")
        cleaned: list[str] = []
        for column in primary_key:
            cleaned.append(self._single_key(column)[0])
        return cleaned

    def _single_key(self, primary_key: str) -> list[str]:
        key = primary_key.strip()
        if not key:
            raise ValueError("expected a primary key")
        return [key]


class _RestManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    apiVersion: Literal["ingestion.dataplatform/v1"]
    kind: Literal["RestApi"]
    metadata: _Metadata
    spec: _RestSpec


class _FilesystemManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    apiVersion: Literal["ingestion.dataplatform/v1"]
    kind: Literal["Filesystem"]
    metadata: _Metadata
    spec: _FilesystemSpec


_Manifest = Annotated[_RestManifest | _FilesystemManifest, Field(discriminator="kind")]
_MANIFEST = TypeAdapter(_Manifest)


def load_manifest(path: str) -> _RestManifest | _FilesystemManifest:
    with open(path, encoding="utf-8") as handle:
        doc = yaml.safe_load(handle)
    return _MANIFEST.validate_python(doc)


def open_source(manifest: _RestManifest | _FilesystemManifest) -> Source:
    if isinstance(manifest, _RestManifest):
        dumped = manifest.spec.model_dump(exclude_none=True)
        spec = cast(RESTAPIConfig, dumped)
        keys = manifest.spec.table_keys()
        return RestSource(manifest.metadata.name, spec, keys)
    spec = manifest.spec
    return FilesystemSource(
        manifest.metadata.name,
        spec.bucket_url,
        spec.file_glob,
        spec.table_name,
        spec.primary_key,
    )
