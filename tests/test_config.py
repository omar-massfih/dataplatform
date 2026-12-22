from pathlib import Path

import pytest

from ingest.config import ConfigError, Pipeline, load

VALID = """
name: weather
dataset: oslo
source:
  type: rest_api
load:
  table: weather_observations
"""


def write_pipeline(tmp_path: Path, text: str) -> str:
    path = tmp_path / "pipeline.yaml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_load_returns_a_pipeline(tmp_path: Path) -> None:
    pipeline = load(write_pipeline(tmp_path, VALID))
    assert pipeline == Pipeline(
        name="weather",
        dataset="oslo",
        source_type="rest_api",
        table="weather_observations",
    )


def test_missing_file_is_a_config_error(tmp_path: Path) -> None:
    path = str(tmp_path / "missing.yaml")
    with pytest.raises(ConfigError, match="missing.yaml"):
        load(path)


def test_invalid_yaml_is_a_config_error(tmp_path: Path) -> None:
    path = write_pipeline(tmp_path, "name: [unterminated\n")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load(path)


def test_non_mapping_is_a_config_error(tmp_path: Path) -> None:
    path = write_pipeline(tmp_path, "- weather\n")
    with pytest.raises(ConfigError, match="expected a mapping"):
        load(path)


@pytest.mark.parametrize(
    "text",
    [
        "dataset: oslo\nsource:\n  type: rest_api\nload:\n  table: weather_observations\n",
        "name: weather\nsource:\n  type: rest_api\nload:\n  table: weather_observations\n",
        "name: weather\ndataset: oslo\nload:\n  table: weather_observations\n",
        "name: weather\ndataset: oslo\nsource:\n  type: rest_api\n",
        "name: weather\ndataset: oslo\nsource: {}\nload:\n  table: weather_observations\n",
        "name: weather\ndataset: oslo\nsource:\n  type: rest_api\nload: {}\n",
    ],
)
def test_missing_required_fields_are_config_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ConfigError):
        load(write_pipeline(tmp_path, text))


@pytest.mark.parametrize(
    "text",
    [
        VALID + "write_disposition: merge\n",
        VALID + "primary_key: [source_id]\n",
        VALID + "merge_key: [source_id]\n",
        VALID.replace(
            "table: weather_observations",
            "table: weather_observations\n  write_disposition: append",
        ),
        VALID.replace("type: rest_api", "type: rest_api\n  write_disposition: append"),
        VALID + "schedule: '0 5 * * *'\n",
    ],
)
def test_unknown_keys_are_config_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ConfigError, match="unexpected"):
        load(write_pipeline(tmp_path, text))


@pytest.mark.parametrize(
    "text",
    [
        VALID.replace("name: weather", "name: ''"),
        VALID.replace("dataset: oslo", "dataset: '  '"),
        VALID.replace("type: rest_api", "type: ''"),
        VALID.replace("table: weather_observations", "table: ''"),
        VALID.replace("name: weather", "name: 1"),
        VALID.replace("load:\n  table: weather_observations", "load: weather_observations"),
    ],
)
def test_invalid_field_values_are_config_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ConfigError):
        load(write_pipeline(tmp_path, text))
