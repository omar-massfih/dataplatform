"""Reading Parquet back out of the bucket — what silver is built on.

dlt ships `filesystem()` and `read_parquet()` but no source function pairing
them, and no TypedDict for the config block, so both are assembled here.
"""

from __future__ import annotations

import os
from typing import Literal, TypedDict

import dlt
from dlt.common.schema.typing import (
    TColumnNames,
    TTableSchemaColumns,
    TWriteDisposition,
)
from dlt.sources import incremental
from dlt.sources.filesystem import (
    filesystem,
    read_csv_duckdb,
    read_jsonl,
    read_parquet,
)

# `csv` is dlt's duckdb reader, not its pandas one — read_csv needs pandas.
# There is no reader for JSON *arrays*, only jsonl.
TReader = Literal["parquet", "csv", "jsonl"]

# spelt as a Literal above so `validate_dict` rejects a typo'd `cvs` in the
# config rather than letting it reach the lookup below as a KeyError
READERS: dict[TReader, object] = {
    "parquet": read_parquet,
    "csv": read_csv_duckdb,
    "jsonl": read_jsonl,
}


class _ResourceRequired(TypedDict):
    name: str
    file_glob: str


class Resource(_ResourceRequired, total=False):
    """Every name is dlt's — `file_glob` from `filesystem()`, the rest from
    `apply_hints()` — but the block is assembled here, so dlt ships no
    TypedDict for it as a whole.

    The *fields* are dlt's own types even so: `TWriteDisposition` rejects a
    typo'd `mrge`, and `TTableSchemaColumns` validates inside `columns`, down
    to `data_type`.
    """

    table_name: str
    write_disposition: TWriteDisposition
    primary_key: TColumnNames
    columns: TTableSchemaColumns
    max_table_nesting: int
    # defaults to SOURCES__FILESYSTEM__*; set it to read a different bucket
    bucket_url: str
    # exists only because dlt demands real credentials for gs:// and s3://
    # even when the bucket is public
    anonymous: bool
    reader: TReader


class Spec(TypedDict):
    resources: list[Resource]


def _anonymous_fs(bucket_url: str):
    """An fsspec filesystem with no credentials, for a public bucket.

    Each backend spells it differently, so this covers the ones we use and
    refuses the rest rather than guessing.
    """
    scheme = bucket_url.split("://", 1)[0]
    if scheme in ("gs", "gcs"):
        import gcsfs

        return gcsfs.GCSFileSystem(token="anon")
    if scheme == "s3":
        import s3fs

        return s3fs.S3FileSystem(anon=True)
    raise ValueError(f"anonymous access not implemented for {scheme}://")


def _resource(res: dict):
    listing: dict = {"file_glob": res["file_glob"]}
    if bucket := res.get("bucket_url"):
        listing["bucket_url"] = bucket
    if res.get("anonymous"):
        # `bucket_url` is optional everywhere else — dlt falls back to the env
        # var — but the scheme is what picks the fsspec backend, so it has to
        # resolve to something here
        anon_bucket = bucket or os.getenv("SOURCES__FILESYSTEM__BUCKET_URL")
        if not anon_bucket:
            raise ValueError(
                f"{res['name']}: anonymous needs a bucket_url (or "
                "SOURCES__FILESYSTEM__BUCKET_URL) — the scheme decides which "
                "credential-free filesystem to build"
            )
        listing["credentials"] = _anonymous_fs(anon_bucket)

    reader = READERS[res.get("reader", "parquet")]
    resource = (
        filesystem(incremental=incremental("modification_date"), **listing) | reader()
    )
    # a clone, and it renames the parent pipe — which is what gives each
    # resource its own incremental cursor
    resource = resource.with_name(res["name"])
    resource.apply_hints(
        table_name=res.get("table_name"),
        write_disposition=res.get("write_disposition"),
        primary_key=res.get("primary_key"),
        columns=res.get("columns"),
    )
    # `is not None`, not truthiness: 0 is a meaningful value here
    if (nesting := res.get("max_table_nesting")) is not None:
        resource.max_table_nesting = nesting
    return resource


def build(source: dict) -> dlt.sources.DltSource:
    # this name ends up in every asset key dagster-dlt derives
    @dlt.source(name="filesystem_source")
    def _source():
        return [_resource(res) for res in source["resources"]]

    return _source()
