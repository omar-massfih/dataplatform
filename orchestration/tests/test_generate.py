from pathlib import Path

from generate import (
    load_dbt,
    load_ingestion,
    merged,
    reconcile_dags,
    render,
    rendered_dags,
)

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def write_yaml(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def test_ingestion_defaults_and_dags_render_one_file_per_entry(tmp_path: Path) -> None:
    path = tmp_path / "ingestion.yaml"
    write_yaml(
        path,
        "defaults:\n"
        "  template: ingestion\n"
        '  start_date: "2026-01-01"\n'
        "  timezone: Europe/Oslo\n"
        "  tags: [ingestion]\n"
        "dags:\n"
        "  - dag_id: ingest_holidays\n"
        "    manifest: holidays.yaml\n"
        '    schedule: "0 3 2 1 *"\n'
        "    asset: holidays_transform\n"
        "  - dag_id: ingest_stations\n"
        "    manifest: stations.yaml\n"
        '    schedule: "0 4 * * *"\n'
        "    asset: stations_transform\n",
    )
    config = load_ingestion(path)
    holidays_payload = merged(config.defaults, config.dags[0])
    stations_payload = merged(config.defaults, config.dags[1])
    holidays = render(holidays_payload, TEMPLATES)
    stations = render(stations_payload, TEMPLATES)
    assert 'dag_id="ingest_holidays"' in holidays
    assert 'dag_id="ingest_stations"' in stations
    assert 'schedule="0 3 2 1 *"' in holidays
    assert 'Asset("holidays_transform")' in holidays
    assert 'Asset("stations_transform")' in stations
    assert "KubernetesPodOperator" in holidays
    assert "ghcr.io/omar-massfih/ingestion" in holidays
    assert "outlets=[ASSET]" in holidays
    assert 'tags=["ingestion"]' in holidays


def test_dbt_defaults_and_dags_render_asset_schedule(tmp_path: Path) -> None:
    path = tmp_path / "dbt.yaml"
    write_yaml(
        path,
        "defaults:\n"
        "  template: dbt\n"
        '  start_date: "2026-01-01"\n'
        "  timezone: Europe/Oslo\n"
        "  tags: [dbt]\n"
        "dags:\n"
        "  - dag_id: dbt_build\n"
        "    schedule:\n"
        "      - holidays_transform\n"
        "      - stations_transform\n",
    )
    config = load_dbt(path)
    payload = merged(config.defaults, config.dags[0])
    rendered = render(payload, TEMPLATES)
    assert 'dag_id="dbt_build"' in rendered
    assert 'Asset("holidays_transform")' in rendered
    assert 'Asset("stations_transform")' in rendered
    assert "KubernetesPodOperator" in rendered
    assert "ghcr.io/omar-massfih/transformation" in rendered
    assert 'cmds=["dbt", "build", "--project-dir", ".", "--profiles-dir", "."]' in rendered
    assert 'tags=["dbt"]' in rendered


def test_reconcile_dags_writes_one_file_per_entry(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    output_dir = tmp_path / "dags"
    config_dir.mkdir()
    write_yaml(
        config_dir / "ingestion.yaml",
        "defaults:\n"
        "  template: ingestion\n"
        '  start_date: "2026-01-01"\n'
        "  timezone: Europe/Oslo\n"
        "  tags: [ingestion]\n"
        "dags:\n"
        "  - dag_id: ingest_trips\n"
        "    manifest: trips.yaml\n"
        '    schedule: "30 3 * * *"\n'
        "    asset: trips_transform\n",
    )
    write_yaml(
        config_dir / "dbt.yaml",
        "defaults:\n"
        "  template: dbt\n"
        '  start_date: "2026-01-01"\n'
        "  timezone: Europe/Oslo\n"
        "  tags: [dbt]\n"
        "dags:\n"
        "  - dag_id: dbt_build\n"
        "    schedule:\n"
        "      - trips_transform\n",
    )
    rendered = rendered_dags(config_dir, TEMPLATES)
    reconcile_dags(output_dir, rendered)
    ingestion = output_dir / "ingest_trips.py"
    dbt = output_dir / "dbt_build.py"
    ingestion_text = ingestion.read_text(encoding="utf-8")
    dbt_text = dbt.read_text(encoding="utf-8")
    assert ingestion_text == rendered["ingest_trips.py"]
    assert dbt_text == rendered["dbt_build.py"]
    assert 'Asset("trips_transform")' in ingestion_text
    assert 'dag_id="dbt_build"' in dbt_text


def test_reconcile_dags_removes_obsolete_python_files(tmp_path: Path) -> None:
    removed = tmp_path / "obsolete.py"
    removed.write_text("obsolete", encoding="utf-8")
    retained = tmp_path / "retained.txt"
    retained.write_text("keep", encoding="utf-8")
    reconcile_dags(tmp_path, {"current.py": "current"})
    assert not removed.exists()
    assert retained.read_text(encoding="utf-8") == "keep"
    assert (tmp_path / "current.py").read_text(encoding="utf-8") == "current"
