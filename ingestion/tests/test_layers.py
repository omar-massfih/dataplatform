"""Verify a pipeline works end-to-end against DuckDB.

- dispatch (run.py): picks a builder by `type`, rejects unknown/missing ones
- full stack: pipeline YAML -> builder -> runner -> DuckDB, real schema + rows
- every shipped pipelines/*.yaml parses and builds (no network)
- structure: a pipeline file declares exactly `bronze`, nothing else

DuckDB (not Postgres) keeps this hermetic — only the API call goes out. Each
subprocess gets its own HOME so dlt's pipeline state / db file stay isolated.
The fixture deliberately hits a small response (a dozen holidays) rather than
the ~88 MB monthly files the real trips fact table loads.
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

from config import ConfigError, parse  # noqa: E402
from sources import SOURCE_TYPES  # noqa: E402


def run_pipeline_file(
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
    assert "rest_api" in SOURCE_TYPES


def _pipeline(tmp_path, name: str, source_type: str | None = "rest_api"):
    """Smallest config the runner accepts: one layer, nothing else."""
    cfg = tmp_path / name
    cfg.write_text(
        "bronze:\n"
        "  pipeline_name: x\n"
        + (f"  type: {source_type}\n" if source_type else "")
        + "  destination: duckdb\n"
        "  dataset_name: y\n"
        "  source:\n"
        "    client: {base_url: 'https://example.test'}\n"
        "    resources: [{name: r, endpoint: {path: p}}]\n"
    )
    return cfg


def test_unknown_type_rejected(tmp_path):
    r = run_pipeline_file(_pipeline(tmp_path, "bad.yaml", "nope"), tmp_path)
    assert r.returncode != 0
    assert "unknown source type" in (r.stdout + r.stderr)


def test_missing_type_rejected(tmp_path):
    r = run_pipeline_file(_pipeline(tmp_path, "no_type.yaml", None), tmp_path)
    assert r.returncode != 0
    assert "missing required fields `{'type'}`" in (r.stdout + r.stderr)


def test_config_validated_before_anything_runs(tmp_path):
    """A bad config produces no pipeline at all, not a half-run one."""
    cfg = _pipeline(tmp_path, "bad_type.yaml", "nope")
    r = run_pipeline_file(cfg, tmp_path)
    assert r.returncode != 0
    assert "bronze.type: unknown source type" in (r.stdout + r.stderr)
    assert not list(tmp_path.rglob("*.duckdb")), "a pipeline ran despite a bad config"


def test_extra_top_level_key_rejected(tmp_path):
    cfg = _pipeline(tmp_path, "extra.yaml")
    cfg.write_text(cfg.read_text() + "landing:\n  write_disposition: merge\n")
    r = run_pipeline_file(cfg, tmp_path)
    assert r.returncode != 0
    assert "received unexpected fields `{'landing'}`" in (r.stdout + r.stderr)


def test_missing_layer_rejected(tmp_path):
    cfg = tmp_path / "no_bronze.yaml"
    cfg.write_text("other:\n  pipeline_name: x\n")
    r = run_pipeline_file(cfg, tmp_path)
    assert r.returncode != 0
    assert "missing required fields `{'bronze'}`" in (r.stdout + r.stderr)


@pytest.mark.parametrize(
    "doc, expected",
    [
        (None, "expected a mapping"),  # an empty file
        (["a", "b"], "expected a mapping"),  # a sequence, not a mapping
        ({"bronze": None}, "invalid type `NoneType`"),
    ],
    ids=["empty", "sequence", "blank-layer"],
)
def test_malformed_config_raises_config_error(doc, expected):
    """A config problem is raised where it's found, as a domain error.

    Not `SystemExit`: deciding the process should stop belongs to the caller,
    and `orchestrator.py` needs to catch this per-job without dying.
    """
    with pytest.raises(ConfigError, match=expected):
        parse(doc, "x.yaml")


def test_config_error_is_catchable_as_exception():
    # orchestrator.py's per-job `except Exception` has to see it — SystemExit
    # inherits BaseException and would sail straight past, killing the scheduler
    assert issubclass(ConfigError, Exception)


def test_malformed_config_reports_without_traceback(tmp_path):
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("")
    r = run_pipeline_file(cfg, tmp_path)
    assert r.returncode == 1
    assert "Traceback" not in (r.stdout + r.stderr)
    assert "expected a mapping" in (r.stdout + r.stderr)


def test_rest_api_source_typo_rejected(tmp_path):
    """The `source:` block is dlt's, so dlt's validator checks it — a plain
    TypedDict check would let an unknown key through."""
    cfg = tmp_path / "typo.yaml"
    cfg.write_text(
        "bronze:\n"
        "  pipeline_name: x\n"
        "  type: rest_api\n"
        "  destination: duckdb\n"
        "  dataset_name: y\n"
        "  source:\n"
        "    client: {base_url: 'https://example.test'}\n"
        "    resources:\n"
        "      - name: r\n"
        "        endpoint: {pathh: p}\n"
    )
    r = run_pipeline_file(cfg, tmp_path)
    assert r.returncode != 0
    assert "bronze.source" in (r.stdout + r.stderr)


def test_write_disposition_typo_rejected(tmp_path):
    """dlt's own field types catch a bad value, not just a bad key."""
    cfg = tmp_path / "wd.yaml"
    cfg.write_text(
        "bronze:\n"
        "  pipeline_name: x\n"
        "  type: rest_api\n"
        "  destination: duckdb\n"
        "  dataset_name: y\n"
        "  source:\n"
        "    client: {base_url: 'https://example.test'}\n"
        "    resources:\n"
        "      - name: r\n"
        "        write_disposition: mrge\n"
        "        endpoint: {path: p}\n"
    )
    r = run_pipeline_file(cfg, tmp_path)
    assert r.returncode != 0
    assert "mrge" in (r.stdout + r.stderr)


# ---- bronze is raw, and the config layer enforces it (no network) -----------


def _bronze(source: dict) -> dict:
    return {
        "bronze": {
            "pipeline_name": "x",
            "type": "rest_api",
            "dataset_name": "y",
            "destination": "duckdb",
            "source": {"client": {"base_url": "https://example.test"}, **source},
        }
    }


def _resource(**hints) -> dict:
    return {"resources": [{"name": "r", "endpoint": {"path": "p"}, **hints}]}


@pytest.mark.parametrize(
    "source, expected",
    [
        (_resource(write_disposition="merge"), "write_disposition"),
        (_resource(write_disposition="replace"), "write_disposition"),
        (_resource(primary_key=["id"]), "primary_key"),
        # the same hints one level up, where resource_defaults applies them to
        # every resource at once — the easier place to miss
        (
            {"resource_defaults": {"write_disposition": "merge"}, **_resource()},
            "write_disposition",
        ),
        ({"resource_defaults": {"primary_key": ["id"]}, **_resource()}, "primary_key"),
    ],
    ids=["merge", "replace", "primary-key", "defaults-merge", "defaults-primary-key"],
)
def test_bronze_rejects_deduplicating_hints(source, expected):
    """A `merge` in bronze is not malformed — dlt would accept it and the rows
    would load. It just stops being a raw tier, so config.py is the only thing
    that can catch it."""
    with pytest.raises(ConfigError, match=expected):
        parse(_bronze(source), "x.yaml")


@pytest.mark.parametrize(
    "source",
    [
        _resource(),  # absent: dlt's own default is already append
        _resource(write_disposition="append"),
        {"resource_defaults": {"write_disposition": "append"}, **_resource()},
    ],
    ids=["absent", "explicit", "in-defaults"],
)
def test_bronze_accepts_append(source):
    assert parse(_bronze(source), "x.yaml")


def test_every_shipped_pipeline_is_raw():
    """The rule and the shipped configs can't drift apart: parse() enforces it,
    so this failing means a pipeline stopped being bronze."""
    for path in sorted((REPO / "pipelines").glob("*.yaml")):
        parse(yaml.safe_load(path.read_text()), str(path))


# ---- shipped pipeline configs actually build (no network) -------------------


@pytest.mark.parametrize(
    "path", sorted((REPO / "pipelines").glob("*.yaml")), ids=lambda p: p.stem
)
def test_shipped_pipeline_builds(path, monkeypatch):
    """Catch a typo'd YAML key here rather than at 03:00 in cron."""
    # a source with `auth:` resolves its credentials at *build* time, not just
    # at run time — a dummy is enough to check config shape without a real one
    monkeypatch.setenv("CREDENTIALS__USERNAME", "test-client-id")
    monkeypatch.setenv("CREDENTIALS__PASSWORD", "")
    for layer in parse(yaml.safe_load(path.read_text())):
        resources = SOURCE_TYPES[layer["type"]].build(layer["source"])
        assert resources, f"{path.name}: {layer['pipeline_name']} built no resources"


# ---- API -> warehouse, for real (network) ----------------------------------


def test_pipeline_loads(tmp_path):
    fixture = REPO / "tests" / "fixtures" / "holidays.yaml"
    r = run_pipeline_file(fixture, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    con = open_db(tmp_path)

    rows = con.execute("select count(*) from cal.holidays").fetchone()[0]
    assert rows > 0
    cols = {c[0] for c in con.execute("describe cal.holidays").fetchall()}
    assert {"date", "local_name"} <= cols
    con.close()  # release the file lock before the next subprocess writes to it

    # duplicates are the point: they are what the API returned that run
    r2 = run_pipeline_file(fixture, tmp_path)
    assert r2.returncode == 0, r2.stdout + r2.stderr
    con2 = open_db(tmp_path)
    rows2 = con2.execute("select count(*) from cal.holidays").fetchone()[0]
    assert rows2 == rows * 2, "append should accumulate, not merge"

    # ...and stay tellable apart, which is what makes them useful not noise
    loads = con2.execute(
        "select count(distinct _dlt_load_id) from cal.holidays"
    ).fetchone()[0]
    assert loads == 2
    distinct = con2.execute(
        "select count(*) from (select distinct date, local_name from cal.holidays)"
    ).fetchone()[0]
    assert distinct == rows
