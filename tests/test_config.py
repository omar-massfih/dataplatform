from pathlib import Path

import pytest

from ingest.config import ConfigError, Source, load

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


def write_manifest(tmp_path: Path, text: str) -> str:
    path = tmp_path / "holidays.yaml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_load_returns_a_source(tmp_path: Path) -> None:
    source = load(write_manifest(tmp_path, VALID))
    assert source == Source(
        name="holidays",
        kind="RestApi",
        spec={
            "client": {"base_url": "https://date.nager.at/api/v3/"},
            "resources": [
                {
                    "name": "public_holidays",
                    "endpoint": {"path": "PublicHolidays/2026/NO"},
                }
            ],
        },
    )


def test_missing_file_is_a_config_error(tmp_path: Path) -> None:
    path = str(tmp_path / "missing.yaml")
    with pytest.raises(ConfigError, match="missing.yaml"):
        load(path)


def test_invalid_yaml_is_a_config_error(tmp_path: Path) -> None:
    path = write_manifest(tmp_path, "kind: [unterminated\n")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load(path)


def test_non_mapping_is_a_config_error(tmp_path: Path) -> None:
    path = write_manifest(tmp_path, "- holidays\n")
    with pytest.raises(ConfigError, match="expected a mapping"):
        load(path)


@pytest.mark.parametrize(
    "text",
    [
        VALID.replace("apiVersion: ingest.dataplatform/v1\n", ""),
        VALID.replace("kind: RestApi\n", ""),
        VALID.replace("metadata:\n  name: holidays\n", ""),
        VALID.replace("  name: holidays\n", ""),
        VALID.replace(
            "spec:\n  client:\n    base_url: https://date.nager.at/api/v3/\n"
            "  resources:\n    - name: public_holidays\n      endpoint:\n"
            "        path: PublicHolidays/2026/NO\n",
            "",
        ),
        VALID.replace("    base_url: https://date.nager.at/api/v3/\n", ""),
        VALID.replace(
            "  resources:\n    - name: public_holidays\n      endpoint:\n"
            "        path: PublicHolidays/2026/NO\n",
            "",
        ),
    ],
)
def test_missing_required_fields_are_config_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ConfigError):
        load(write_manifest(tmp_path, text))


@pytest.mark.parametrize(
    "text",
    [
        VALID + "write_disposition: merge\n",
        VALID + "primary_key: [date]\n",
        VALID + "merge_key: [date]\n",
        VALID.replace(
            "        path: PublicHolidays/2026/NO\n",
            "        path: PublicHolidays/2026/NO\n      write_disposition: append\n",
        ),
        VALID.replace(
            "        path: PublicHolidays/2026/NO\n",
            "        path: PublicHolidays/2026/NO\n      primary_key: [date]\n",
        ),
        VALID.replace(
            "        path: PublicHolidays/2026/NO\n",
            "        path: PublicHolidays/2026/NO\n      merge_key: [date]\n",
        ),
        VALID + "schedule: '0 5 * * *'\n",
    ],
)
def test_unknown_keys_are_config_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ConfigError, match="unexpected"):
        load(write_manifest(tmp_path, text))


@pytest.mark.parametrize(
    "text",
    [
        VALID.replace("apiVersion: ingest.dataplatform/v1", "apiVersion: v1"),
        VALID.replace("kind: RestApi", "kind: Filesystem"),
        VALID.replace("name: holidays", "name: ''"),
        VALID.replace("name: holidays", "name: 1"),
        VALID.replace(
            "spec:\n  client:\n    base_url: https://date.nager.at/api/v3/\n"
            "  resources:\n    - name: public_holidays\n      endpoint:\n"
            "        path: PublicHolidays/2026/NO\n",
            "spec: holidays\n",
        ),
    ],
)
def test_invalid_field_values_are_config_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ConfigError):
        load(write_manifest(tmp_path, text))
