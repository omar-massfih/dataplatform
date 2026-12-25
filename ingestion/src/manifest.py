from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class _Metadata(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        str_min_length=1,
    )
    name: str


class FilesystemSpec(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        str_min_length=1,
    )
    bucket_url: str
    file_glob: str
    table_name: str
    primary_key: list[str] = Field(min_length=1)


class RestManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    apiVersion: Literal["ingestion.dataplatform/v1"]
    kind: Literal["RestApi"]
    metadata: _Metadata
    spec: dict[str, object]


class FilesystemManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    apiVersion: Literal["ingestion.dataplatform/v1"]
    kind: Literal["Filesystem"]
    metadata: _Metadata
    spec: FilesystemSpec


_Manifest = Annotated[RestManifest | FilesystemManifest, Field(discriminator="kind")]
_MANIFEST = TypeAdapter(_Manifest)


def load_manifest(path: str) -> RestManifest | FilesystemManifest:
    with open(path, encoding="utf-8") as handle:
        doc = yaml.safe_load(handle)
    return _MANIFEST.validate_python(doc)
