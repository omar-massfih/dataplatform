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
        "    resources: [{name: r, endpoint: {path: p}}]\n" + "silver:\n"
        "  pipeline_name: s\n"
        "  type: filesystem_source\n"
        "  destination: duckdb\n"
        "  dataset_name: y\n"
        "  source: {resources: [{name: r, file_glob: 'g/*.parquet'}]}\n"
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
    cfg.write_text(cfg.read_text() + "gold:\n  write_disposition: merge\n")
    r = run_pipeline_file(cfg, tmp_path)
    assert r.returncode != 0
    assert "received unexpected fields `{'gold'}`" in (r.stdout + r.stderr)


def test_missing_layer_rejected(tmp_path):
    cfg = tmp_path / "no_layers.yaml"
    cfg.write_text("other:\n  pipeline_name: x\n")
    r = run_pipeline_file(cfg, tmp_path)
    out = r.stdout + r.stderr
    assert r.returncode != 0
    # both are required; the set's order is not stable, so check names not text
    assert "missing required fields" in out
    assert "'bronze'" in out and "'silver'" in out


@pytest.mark.parametrize(
    "doc, expected",
    [
        (None, "expected a mapping"),  # an empty file
        (["a", "b"], "expected a mapping"),  # a sequence, not a mapping
        ({"bronze": None, "silver": None}, "invalid type `NoneType`"),
    ],
    ids=["empty", "sequence", "blank-layer"],
)
def test_malformed_config_raises_config_error(doc, expected):
    """A config problem is raised where it's found, as a domain error.

    Not `SystemExit`: deciding the process should stop belongs to the caller,
    and Dagster needs to fail one run without taking the daemon down.
    """
    with pytest.raises(ConfigError, match=expected):
        parse(doc, "x.yaml")


def test_config_error_is_catchable_as_exception():
    # a run-level `except Exception` has to see it — SystemExit inherits
    # BaseException and would sail straight past, killing the daemon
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
        "        endpoint: {pathh: p}\n" + "silver:\n"
        "  pipeline_name: s\n"
        "  type: filesystem_source\n"
        "  destination: duckdb\n"
        "  dataset_name: y\n"
        "  source: {resources: [{name: r, file_glob: 'g/*.parquet'}]}\n"
    )
    r = run_pipeline_file(cfg, tmp_path)
    assert r.returncode != 0
    assert "bronze.source" in (r.stdout + r.stderr)


@pytest.mark.parametrize("key, value", [("schedule", "0 5 * * *"), ("enabled", True)])
def test_schedule_on_silver_rejected(tmp_path, key, value):
    """Only bronze is scheduled — silver runs as its asset dependency. A
    `schedule:` on silver would look like it moved something and move nothing.
    """
    doc = yaml.safe_load(_pipeline(tmp_path, "sched.yaml").read_text())
    doc["silver"][key] = value
    with pytest.raises(ConfigError, match=f"silver.{key}"):
        parse(doc, "sched.yaml")


def test_reader_typo_rejected(tmp_path):
    """`reader` is a Literal, so the validator catches `cvs` here rather than
    letting it reach the READERS lookup as a KeyError."""
    doc = yaml.safe_load(_pipeline(tmp_path, "reader.yaml").read_text())
    doc["silver"]["source"]["resources"][0]["reader"] = "cvs"
    with pytest.raises(ConfigError, match="reader=cvs"):
        parse(doc, "reader.yaml")


def test_anonymous_without_bucket_url_reports_clearly(monkeypatch):
    """`bucket_url` is optional in general, but anonymous access needs one: the
    scheme picks the fsspec backend."""
    monkeypatch.delenv("SOURCES__FILESYSTEM__BUCKET_URL", raising=False)
    with pytest.raises(ValueError, match="anonymous needs a bucket_url"):
        SOURCE_TYPES["filesystem_source"].build(
            {"resources": [{"name": "r", "file_glob": "g/*.csv", "anonymous": True}]}
        )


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
        "        endpoint: {path: p}\n" + "silver:\n"
        "  pipeline_name: s\n"
        "  type: filesystem_source\n"
        "  destination: duckdb\n"
        "  dataset_name: y\n"
        "  source: {resources: [{name: r, file_glob: 'g/*.parquet'}]}\n"
    )
    r = run_pipeline_file(cfg, tmp_path)
    assert r.returncode != 0
    assert "mrge" in (r.stdout + r.stderr)


def _bronze(source: dict) -> dict:
    return {
        "bronze": {
            "pipeline_name": "x",
            "type": "rest_api",
            "dataset_name": "y",
            "destination": "duckdb",
            "source": {"client": {"base_url": "https://example.test"}, **source},
        },
        "silver": {
            "pipeline_name": "s",
            "type": "filesystem_source",
            "dataset_name": "y",
            "destination": "duckdb",
            "source": {"resources": [{"name": "r", "file_glob": "g/*.parquet"}]},
        },
    }


def _resource(**hints) -> dict:
    return {"resources": [{"name": "r", "endpoint": {"path": "p"}, **hints}]}


@pytest.mark.parametrize(
    "source, expected",
    [
        (_resource(write_disposition="merge"), "write_disposition"),
        (_resource(write_disposition="replace"), "write_disposition"),
        (_resource(primary_key=["id"]), "primary_key"),
        # resource_defaults applies to every resource at once — easier to miss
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


@pytest.mark.parametrize(
    "path", sorted((REPO / "pipelines").glob("*.yaml")), ids=lambda p: p.stem
)
def test_shipped_pipeline_builds(path, monkeypatch):
    """Catch a typo'd YAML key here rather than at 03:00 in cron."""
    # `auth:` resolves credentials at *build* time, so a dummy is needed
    monkeypatch.setenv("CREDENTIALS__USERNAME", "test-client-id")
    monkeypatch.setenv("CREDENTIALS__PASSWORD", "")
    for layer in parse(yaml.safe_load(path.read_text())):
        resources = SOURCE_TYPES[layer["type"]].build(layer["source"])
        assert resources, f"{path.name}: {layer['pipeline_name']} built no resources"


def test_pipeline_loads(tmp_path):
    """bronze -> bucket -> silver, the whole path the real pipelines take."""
    fixture = REPO / "tests" / "fixtures" / "holidays.yaml"
    bucket = f"file://{tmp_path / 'bucket'}"
    env = {
        "DESTINATION__FILESYSTEM__BUCKET_URL": bucket,
        "SOURCES__FILESYSTEM__BUCKET_URL": bucket,
    }
    # no DLT_DESTINATION: the fixture's layers target different destinations,
    # and a global override would force both onto one
    r = run_pipeline_file(fixture, tmp_path, extra_env=env, dlt_destination=None)
    assert r.returncode == 0, r.stdout + r.stderr

    # bronze landed dated parquet, not jsonl
    parquet = list((tmp_path / "bucket").rglob("*.parquet"))
    assert parquet, "bronze wrote no parquet to the bucket"
    assert parquet[0].parent.name.count("-") == 2, "expected a dated partition"

    con = open_db(tmp_path)
    rows = con.execute("select count(*) from cal.holidays").fetchone()[0]
    assert rows > 0
    cols = {c[0] for c in con.execute("describe cal.holidays").fetchall()}
    assert {"date", "local_name"} <= cols
    con.close()  # release the file lock before the next subprocess writes

    # bronze appends a second file; silver merges, so its rows must not double
    r2 = run_pipeline_file(fixture, tmp_path, extra_env=env, dlt_destination=None)
    assert r2.returncode == 0, r2.stdout + r2.stderr
    assert len(list((tmp_path / "bucket").rglob("*.parquet"))) == len(parquet) + 1

    con2 = open_db(tmp_path)
    rows2 = con2.execute("select count(*) from cal.holidays").fetchone()[0]
    distinct2 = con2.execute(
        "select count(*) from (select distinct date, local_name from cal.holidays)"
    ).fetchone()[0]
    assert rows2 == distinct2 == rows


def test_dagster_silver_depends_on_bronze():
    """The reason for Dagster: ordering is an edge, not a gap between crons.

    Under the old scheduler silver fired 30 minutes after bronze whether or
    not bronze succeeded, read a stale bucket, and reported success.
    """
    import definitions

    defs = definitions.build_defs()
    upstream = defs.get_repository_def().asset_graph.asset_dep_graph["upstream"]

    for path in sorted((REPO / "pipelines").glob("*.yaml")):
        source = path.stem
        bronze = {k for k in upstream if k.path[:2] == ["bronze", source]}
        silver = {k for k in upstream if k.path[:2] == ["silver", source]}
        assert bronze and silver, f"{source}: expected both tiers"

        for key in bronze:
            assert upstream[key] == set(), f"{key} should be a root"
        for key in silver:
            # every bronze resource, since silver globs whatever bronze wrote
            assert upstream[key] == bronze, f"{key} must depend on all of {bronze}"


def test_dagster_assets_are_per_dlt_resource():
    """dagster-dlt gives one asset per dlt resource, not one per layer."""
    import definitions

    defs = definitions.build_defs()
    keys = {
        "/".join(k.path)
        for k in defs.get_repository_def().asset_graph.asset_dep_graph["upstream"]
    }
    # holidays lists a resource per year, so bronze is three assets
    assert {
        "bronze/holidays/no_2025",
        "bronze/holidays/no_2026",
        "bronze/holidays/no_2027",
    } <= keys
    # trips discovers its months from the bucket listing instead, so one
    assert {"bronze/bysykkel_trips/trips", "silver/bysykkel_trips/trips"} <= keys


def test_dagster_one_schedule_per_pipeline_file():
    """Scheduled per file, not per layer — silver runs by dependency."""
    import definitions

    defs = definitions.build_defs()
    schedules = {s.name: s for s in defs.get_repository_def().schedule_defs}

    for path in sorted((REPO / "pipelines").glob("*.yaml")):
        bronze = parse(yaml.safe_load(path.read_text()), str(path))[0]
        assert schedules[f"{path.stem}_schedule"].cron_schedule == bronze["schedule"]
