from __future__ import annotations

from dlt.sources.filesystem import filesystem, read_jsonl, read_parquet

READERS = {"jsonl": read_jsonl, "parquet": read_parquet}


def build(source_cfg: dict):
    reader = READERS[source_cfg.get("file_format", "jsonl")]
    resource = filesystem(file_glob=source_cfg["file_glob"]) | reader()
    resource = resource.with_name(source_cfg.get("resource_name", "raw"))

    hints = {
        k: source_cfg[k]
        for k in ("table_name", "write_disposition", "primary_key")
        if k in source_cfg
    }
    if hints:
        resource.apply_hints(**hints)

    return resource
