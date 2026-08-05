"""Verify the layers work end-to-end against DuckDB.

- dispatch (run.py): picks a builder by `type`, rejects unknown/missing ones
- bronze (builders/rest_api.py): raw rest_api ingest + `add_fields` injection
- silver: a dlt.transformer chained off bronze that drops rows missing any
  `require_fields` (nested dotted paths) and writes a cleaned table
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
from builders.rest_api import _get_path, _inject, _is_complete  # noqa: E402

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


# ---- bronze: add_fields injection (pure) -----------------------------------


def test_inject_adds_constant_columns():
    assert _inject({"time": "t"}, fields={"location": "Oslo"}) == {
        "location": "Oslo",
        "time": "t",
    }


def test_inject_does_not_clobber_item_values():
    # the API item wins over an injected default (item is spread last)
    assert _inject({"location": "real"}, fields={"location": "x"})["location"] == "real"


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


def test_is_complete_true_when_all_present():
    assert _is_complete({"a": 1, "b": {"c": 2}}, require_fields=["a", "b.c"]) is True


def test_is_complete_false_when_any_missing():
    assert _is_complete({"a": 1, "b": {}}, require_fields=["a", "b.c"]) is False


# ---- full stack: bronze + silver into DuckDB (network) ---------------------


def test_bronze_and_silver_load(tmp_path):
    fixture = REPO / "tests" / "fixtures" / "weather_bronze_silver.yaml"
    r = run_source(fixture, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    con = open_db(tmp_path)

    # bronze = raw ingest; add_fields injected `location`; nested temp flattened
    bronze = con.execute("select count(*) from met_no.forecast").fetchone()[0]
    assert bronze > 0
    bcols = {c[0] for c in con.execute("describe met_no.forecast").fetchall()}
    assert {"location", "time", TEMP_COL} <= bcols

    # silver = bronze minus rows missing the required field, and nothing else
    silver = con.execute("select count(*) from met_no.forecast_silver").fetchone()[0]
    silver_nulls = con.execute(
        f"select count(*) from met_no.forecast_silver where {TEMP_COL} is null"
    ).fetchone()[0]
    bronze_complete = con.execute(
        f"select count(*) from met_no.forecast where {TEMP_COL} is not null"
    ).fetchone()[0]

    assert silver_nulls == 0  # silver dropped incomplete rows
    assert silver == bronze_complete  # silver == exactly bronze's complete rows
    assert silver <= bronze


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
    raw = con.execute("select count(*) from met_no.forecast_raw").fetchone()[0]
    assert raw > 0
    rcols = {c[0] for c in con.execute("describe met_no.forecast_raw").fetchall()}
    assert {"location", "time", TEMP_COL} <= rcols
    con.close()  # release the file lock before the next subprocess writes to it

    # merge on (location, time): re-running landing+raw must not duplicate rows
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
    raw2 = con2.execute("select count(*) from met_no.forecast_raw").fetchone()[0]
    distinct2 = con2.execute(
        "select count(distinct (location, time)) from met_no.forecast_raw"
    ).fetchone()[0]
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
