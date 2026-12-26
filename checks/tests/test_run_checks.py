from pathlib import Path

import run

ROOT = Path(__file__).resolve().parents[2]


def test_run_discovers_shared_ingestion_and_transformation_checks() -> None:
    names = []
    for path in run.check_paths(ROOT):
        names.append(path.name)
    assert "check_no_comments.py" in names
    assert "check_allowed_imports.py" in names
    assert "check_ingestion_main.py" in names
    assert "check_nested_calls.py" in names
    assert "check_nesting.py" in names
    assert "check_select_star.py" in names
    assert "check_staging_join.py" in names
    assert "check_generated_dags.py" in names


def test_clean_repo_passes() -> None:
    assert run.main([str(ROOT)]) == 0
