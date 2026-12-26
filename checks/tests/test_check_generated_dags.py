from pathlib import Path

import check_generated_dags
import check_no_comments

ROOT = Path(__file__).resolve().parents[2]
MESSAGE = "generated dag is stale"


def test_clean_repo_generated_dags_match() -> None:
    assert check_generated_dags.check_tree(ROOT) == []


def test_stale_generated_dag_is_forbidden(tmp_path: Path) -> None:
    orchestration = tmp_path / "orchestration"
    config_dir = orchestration / "config"
    template_dir = orchestration / "templates"
    dags_dir = orchestration / "dags"
    config_dir.mkdir(parents=True)
    template_dir.mkdir()
    dags_dir.mkdir()
    source_templates = ROOT / "orchestration" / "templates"
    ingestion = source_templates / "ingestion.py.j2"
    dbt = source_templates / "dbt.py.j2"
    ingestion_text = ingestion.read_text(encoding="utf-8")
    dbt_text = dbt.read_text(encoding="utf-8")
    (template_dir / "ingestion.py.j2").write_text(ingestion_text, encoding="utf-8")
    (template_dir / "dbt.py.j2").write_text(dbt_text, encoding="utf-8")
    (config_dir / "ingestion.yaml").write_text(
        "defaults:\n"
        "  template: ingestion\n"
        '  start_date: "2026-01-01"\n'
        "  timezone: Europe/Oslo\n"
        "  tags: [ingestion]\n"
        "dags:\n"
        "  - dag_id: ingest_holidays\n"
        "    manifest: holidays.yaml\n"
        '    schedule: "0 3 2 1 *"\n'
        "    asset: holidays_transform\n",
        encoding="utf-8",
    )
    (config_dir / "dbt.yaml").write_text(
        "defaults:\n"
        "  template: dbt\n"
        '  start_date: "2026-01-01"\n'
        "  timezone: Europe/Oslo\n"
        "  tags: [dbt]\n"
        "dags:\n"
        "  - dag_id: dbt_build\n"
        "    schedule:\n"
        "      - holidays_transform\n",
        encoding="utf-8",
    )
    (dags_dir / "ingest_holidays.py").write_text("stale\n", encoding="utf-8")
    (dags_dir / "dbt_build.py").write_text("stale\n", encoding="utf-8")
    findings = check_generated_dags.check_tree(tmp_path)
    messages = []
    for finding in findings:
        messages.append(finding.message)
    assert messages == [MESSAGE, MESSAGE]
    assert isinstance(findings[0], check_no_comments.Finding)
