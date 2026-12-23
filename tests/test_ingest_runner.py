import sys
from pathlib import Path

import pytest

from ingest.ingest_runner.main import main
from ingest.manifest import ManifestError

VALID = """
apiVersion: ingest.dataplatform/v1
kind: RestApi
metadata:
  name: holidays
spec:
  client:
    base_url: https://date.nager.at/api/v3/
  resources:
    - name: public_holidays
      endpoint:
        path: PublicHolidays/2026/NO
"""


def write_manifest(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def set_argv(monkeypatch: pytest.MonkeyPatch, *paths: str) -> None:
    monkeypatch.setattr(sys, "argv", ["main.py", *paths])


def test_main_loads_one_manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write_manifest(tmp_path, "holidays.yaml", VALID)
    set_argv(monkeypatch, path)
    main()


def test_main_loads_several_manifests(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = write_manifest(tmp_path, "holidays.yaml", VALID)
    second = write_manifest(tmp_path, "weather.yaml", VALID.replace("holidays", "weather"))
    set_argv(monkeypatch, first, second)
    main()


def test_main_without_paths_is_a_manifest_error(monkeypatch: pytest.MonkeyPatch) -> None:
    set_argv(monkeypatch)
    with pytest.raises(ManifestError):
        main()


def test_main_missing_file_is_a_manifest_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = str(tmp_path / "missing.yaml")
    set_argv(monkeypatch, path)
    with pytest.raises(ManifestError, match="missing.yaml"):
        main()


def test_main_invalid_manifest_is_a_manifest_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_manifest(tmp_path, "holidays.yaml", "kind: RestApi\n")
    set_argv(monkeypatch, path)
    with pytest.raises(ManifestError):
        main()
