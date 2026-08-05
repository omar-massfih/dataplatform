"""Verify the layers work end-to-end against DuckDB.

- dispatch (run.py): picks a builder by `type`, rejects unknown/missing ones
- bronze (dlt's rest_api_resources directly, builders/filesystem_source.py):
  each resource loads into its own table (named after the resource) — no
  shared table across resources, so no need to inject a distinguishing
  column onto every row
- silver (transforms/silver.py): builder-agnostic — a dlt.transformer chained onto
  whatever a builder returned, dropping rows missing any `require_fields`.
  Applied by run.py, not by individual builders, so it works the same for a
  rest_api bronze resource and a filesystem_source raw resource.
- full stack: source YAML -> builder -> runner -> DuckDB, real schema + rows

DuckDB (not Postgres) keeps this hermetic — only the API call goes out. Each
subprocess gets its own HOME so dlt's pipeline state / db file stay isolated.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import duckdb

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from builders import BUILDERS  # noqa: E402
from transforms.silver import _get_path, _is_complete  # noqa: E402

TEMP_COL = "data__instant__details__air_temperature"  # dlt-flattened nested field


def run_source(
    yaml_path: Path,
    workdir: Path,
    extra_env: dict | None = None,
    dlt_destination: str | None = "duckdb",
) -> subprocess.CompletedProcess:
    env = {**os.environ, "HOME": str(workdir)}
    if dlt_destination is not None:
        env["DLT_DESTINATION"] = dlt_destination
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, str(REPO / "run.py"), str(yaml_path)],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
    )


def open_db(workdir: Path) -> duckdb.DuckDBPyConnection:
    dbs = list(workdir.rglob("*.duckdb"))
    assert dbs, "runner produced no DuckDB file"
    return duckdb.connect(str(dbs[0]))


# ---- dispatch layer (no network) -------------------------------------------


def test_rest_api_builder_registered():
    assert "rest_api" in BUILDERS


def test_filesystem_source_builder_registered():
    assert "filesystem_source" in BUILDERS


def test_unknown_type_rejected(tmp_path):
    cfg = tmp_path / "bad.yaml"
    cfg.write_text(
        "type: nope\npipeline_name: x\ndestination: duckdb\ndataset_name: y\nsource: {}\n"
    )
    r = run_source(cfg, tmp_path)
    assert r.returncode != 0
    assert "unknown source type" in (r.stdout + r.stderr)


def test_missing_type_rejected(tmp_path):
    cfg = tmp_path / "no_type.yaml"
    cfg.write_text(
        "pipeline_name: x\ndestination: duckdb\ndataset_name: y\nsource: {}\n"
    )
    r = run_source(cfg, tmp_path)
    assert r.returncode != 0
    assert "missing required 'type'" in (r.stdout + r.stderr)


# ---- silver: completeness filtering (pure) ---------------------------------


def test_get_path_reads_nested():
    item = {"data": {"instant": {"details": {"air_temperature": 21.4}}}}
    assert _get_path(item, "data.instant.details.air_temperature") == 21.4


def test_get_path_missing_returns_none():
    assert (
        _get_path({"data": {"instant": {}}}, "data.instant.details.air_temperature")
        is None
    )


def test_get_path_wrong_shape_returns_none():
    assert _get_path({"data": 5}, "data.instant") is None


def test_get_path_reads_flattened_fallback():
    # what a typed-file readback (e.g. parquet) actually looks like: dlt already
    # flattened the nested path into one dunder-joined key at write time
    item = {"data__instant__details__air_temperature": 21.4}
    assert _get_path(item, "data.instant.details.air_temperature") == 21.4


def test_get_path_missing_flattened_returns_none():
    assert _get_path({}, "data.instant.details.air_temperature") is None


def test_is_complete_true_when_all_present():
    assert _is_complete({"a": 1, "b": {"c": 2}}, require_fields=["a", "b.c"]) is True


def test_is_complete_false_when_any_missing():
    assert _is_complete({"a": 1, "b": {}}, require_fields=["a", "b.c"]) is False


# ---- landing + raw: filesystem write, then read back (network) -------------


def test_landing_and_raw_load(tmp_path):
    fixture = REPO / "tests" / "fixtures" / "weather_landing_raw.yaml"
    bucket_url = f"file://{tmp_path / 'bucket'}"
    r = run_source(
        fixture,
        tmp_path,
        extra_env={
            "DESTINATION__FILESYSTEM__BUCKET_URL": bucket_url,
            "SOURCES__FILESYSTEM__BUCKET_URL": bucket_url,
        },
        dlt_destination=None,  # respect the fixture's own per-pipeline destinations
    )
    assert r.returncode == 0, r.stdout + r.stderr
    con = open_db(tmp_path)

    # raw = landed files read back and merged into a real table
    raw = con.execute("select count(*) from met_no.oslo").fetchone()[0]
    assert raw > 0
    rcols = {c[0] for c in con.execute("describe met_no.oslo").fetchall()}
    assert {"time", TEMP_COL} <= rcols

    # silver on the raw path: proves transforms/silver.py's flattened-key fallback actually
    # works against real parquet-readback data, not just nested live-API items;
    # table_name defaults to <resource>_silver (oslo_silver), no shared table
    raw_silver = con.execute("select count(*) from met_no.oslo_silver").fetchone()[0]
    assert 0 < raw_silver <= raw
    silver_nulls = con.execute(
        f"select count(*) from met_no.oslo_silver where {TEMP_COL} is null"
    ).fetchone()[0]
    assert silver_nulls == 0
    con.close()  # release the file lock before the next subprocess writes to it

    # merge on time: re-running landing+raw must not duplicate rows
    r2 = run_source(
        fixture,
        tmp_path,
        extra_env={
            "DESTINATION__FILESYSTEM__BUCKET_URL": bucket_url,
            "SOURCES__FILESYSTEM__BUCKET_URL": bucket_url,
        },
        dlt_destination=None,
    )
    assert r2.returncode == 0, r2.stdout + r2.stderr
    con2 = open_db(tmp_path)
    raw2 = con2.execute("select count(*) from met_no.oslo").fetchone()[0]
    distinct2 = con2.execute("select count(distinct time) from met_no.oslo").fetchone()[
        0
    ]
    assert raw2 == distinct2


def test_no_silver_table_when_not_configured(tmp_path):
    fixture = REPO / "tests" / "fixtures" / "weather_no_silver.yaml"
    r = run_source(fixture, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    con = open_db(tmp_path)

    tables = {
        t[0]
        for t in con.execute(
            "select table_name from information_schema.tables where table_schema='met_no'"
        ).fetchall()
    }
    assert "forecast" in tables
    assert not any("silver" in t for t in tables)
