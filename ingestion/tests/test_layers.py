"""Verify the layers work end-to-end against DuckDB.

- dispatch (run.py): picks a builder by `type`, rejects unknown/missing ones
- bronze (dlt's rest_api_resources directly, builders/filesystem_source.py):
  each resource loads into its own table, named after the resource, unless it
  asks for a shared one via `table_name`
- silver (transforms/silver.py): builder-agnostic — a dlt.transformer chained onto
  whatever a builder returned, dropping rows missing any `require_fields`.
  Applied by run.py, not by individual builders, so it works the same for a
  rest_api bronze resource and a filesystem_source raw resource.
- full stack: source YAML -> builder -> runner -> DuckDB, real schema + rows
- every shipped sources/*.yaml parses and builds (no network)
- structure: a source declares exactly landing/bronze/silver, nothing else

DuckDB (not Postgres) keeps this hermetic — only the API call goes out. Each
subprocess gets its own HOME so dlt's pipeline state / db file stay isolated.
Fixtures deliberately hit small responses (a dozen holidays, a few dozen
hours) rather than the ~88 MB monthly files the real trips fact table loads.

Note `_get_path`'s dunder fallback is now only unit-tested: no live fixture
exercises a nested path anymore.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from builders import BUILDERS  # noqa: E402
from run import ConfigError, iter_pipelines  # noqa: E402
from transforms.silver import _get_path, _is_complete  # noqa: E402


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


def _layered(tmp_path, name: str, landing_type: str | None = "rest_api"):
    """Smallest config the runner accepts: all three keys, nothing else."""
    cfg = tmp_path / name
    cfg.write_text(
        "landing:\n"
        "  pipeline_name: x_landing\n"
        + (f"  type: {landing_type}\n" if landing_type else "")
        + "  destination: duckdb\n"
        "  dataset_name: y\n"
        "  source: {}\n"
        "bronze:\n"
        "  pipeline_name: x\n"
        "  type: filesystem_source\n"
        "  destination: duckdb\n"
        "  dataset_name: y\n"
        "  source: {resources: []}\n"
        "silver:\n"
        "  write_disposition: merge\n"
    )
    return cfg


def test_unknown_type_rejected(tmp_path):
    r = run_source(_layered(tmp_path, "bad.yaml", "nope"), tmp_path)
    assert r.returncode != 0
    assert "unknown source type" in (r.stdout + r.stderr)


def test_missing_type_rejected(tmp_path):
    r = run_source(_layered(tmp_path, "no_type.yaml", None), tmp_path)
    assert r.returncode != 0
    assert "missing required 'type'" in (r.stdout + r.stderr)


def test_extra_top_level_key_rejected(tmp_path):
    cfg = _layered(tmp_path, "extra.yaml")
    cfg.write_text(cfg.read_text() + "gold:\n  write_disposition: merge\n")
    r = run_source(cfg, tmp_path)
    assert r.returncode != 0
    assert "unknown top-level key(s) ['gold']" in (r.stdout + r.stderr)


def test_missing_layer_rejected(tmp_path):
    cfg = _layered(tmp_path, "no_silver.yaml")
    cfg.write_text(cfg.read_text().split("silver:")[0])
    r = run_source(cfg, tmp_path)
    assert r.returncode != 0
    assert "missing required key(s) ['silver']" in (r.stdout + r.stderr)


@pytest.mark.parametrize(
    "doc, expected",
    [
        (None, "got nothing"),  # an empty file
        (["a", "b"], "got list"),  # a sequence, not a mapping
        ({"landing": None, "bronze": None, "silver": None}, "must each be a block"),
    ],
    ids=["empty", "sequence", "blank-layers"],
)
def test_malformed_config_raises_config_error(doc, expected):
    """A config problem is raised where it's found, as a domain error.

    Not `SystemExit`: deciding the process should stop belongs to the caller,
    and `orchestrator.py` needs to catch this per-job without dying.
    """
    with pytest.raises(ConfigError, match=expected):
        list(iter_pipelines(doc, "x.yaml"))


def test_config_error_is_catchable_as_exception():
    # orchestrator.py's per-job `except Exception` has to see it — SystemExit
    # inherits BaseException and would sail straight past, killing the scheduler
    assert issubclass(ConfigError, Exception)


def test_malformed_config_reports_without_traceback(tmp_path):
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("")
    r = run_source(cfg, tmp_path)
    assert r.returncode == 1
    assert "Traceback" not in (r.stdout + r.stderr)
    assert "expected a mapping" in (r.stdout + r.stderr)


# ---- shipped source configs actually build (no network) ---------------------


@pytest.mark.parametrize(
    "path", sorted((REPO / "sources").glob("*.yaml")), ids=lambda p: p.stem
)
def test_shipped_source_builds(path, monkeypatch):
    """Catch a typo'd YAML key here rather than at 03:00 in cron."""
    # a source with `auth:` resolves its credentials at *build* time, not just
    # at run time — a dummy is enough to check config shape without a real one
    monkeypatch.setenv("CREDENTIALS__USERNAME", "test-client-id")
    monkeypatch.setenv("CREDENTIALS__PASSWORD", "")
    for cfg, _ in iter_pipelines(yaml.safe_load(path.read_text())):
        resources = BUILDERS[cfg["type"]](cfg["source"])
        assert resources, f"{path.name}: {cfg['pipeline_name']} built no resources"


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


# ---- landing + bronze: filesystem write, then read back (network) -----------


def test_landing_and_bronze_load(tmp_path):
    fixture = REPO / "tests" / "fixtures" / "holidays_landing_bronze.yaml"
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

    # bronze = landed files read back and merged into a real table
    bronze = con.execute("select count(*) from cal.holidays").fetchone()[0]
    assert bronze > 0
    cols = {c[0] for c in con.execute("describe cal.holidays").fetchall()}
    assert {"date", "local_name"} <= cols

    # silver on the bronze path: table_name defaults to <resource>_silver
    silver = con.execute("select count(*) from cal.holidays_silver").fetchone()[0]
    assert 0 < silver <= bronze
    nulls = con.execute(
        "select count(*) from cal.holidays_silver where local_name is null"
    ).fetchone()[0]
    assert nulls == 0
    con.close()  # release the file lock before the next subprocess writes to it

    # merge on date: re-running landing+bronze must not duplicate rows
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
    bronze2 = con2.execute("select count(*) from cal.holidays").fetchone()[0]
    distinct2 = con2.execute(
        "select count(*) from (select distinct date, local_name from cal.holidays)"
    ).fetchone()[0]
    assert bronze2 == distinct2
