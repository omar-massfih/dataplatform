from pathlib import Path

import pytest

from ingest.manifest import ManifestError, Source, load

ROOT = Path(__file__).resolve().parents[1]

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


def test_holidays_manifest_loads() -> None:
    source = load(str(ROOT / "ingest" / "source_config" / "holidays.yaml"))
    assert source.name == "holidays"
    assert source.kind == "RestApi"
    assert source.spec["client"]["base_url"] == "https://date.nager.at/api/v3/"
    assert [resource["name"] for resource in source.spec["resources"]] == [
        "no_2025",
        "no_2026",
        "no_2027",
    ]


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


def test_missing_file_is_a_manifest_error(tmp_path: Path) -> None:
    path = str(tmp_path / "missing.yaml")
    with pytest.raises(ManifestError, match="missing.yaml"):
        load(path)


def test_invalid_yaml_is_a_manifest_error(tmp_path: Path) -> None:
    path = write_manifest(tmp_path, "kind: [unterminated\n")
    with pytest.raises(ManifestError):
        load(path)


def test_non_mapping_is_a_manifest_error(tmp_path: Path) -> None:
    path = write_manifest(tmp_path, "- holidays\n")
    with pytest.raises(ManifestError):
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
def test_missing_required_fields_are_manifest_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ManifestError):
        load(write_manifest(tmp_path, text))


@pytest.mark.parametrize(
    "text",
    [
        VALID + "write_disposition: merge\n",
        VALID + "primary_key: [date]\n",
        VALID + "merge_key: [date]\n",
        VALID + "schedule: '0 5 * * *'\n",
    ],
)
def test_unknown_keys_are_manifest_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ManifestError):
        load(write_manifest(tmp_path, text))


def test_dlt_resource_hints_in_spec_are_accepted(tmp_path: Path) -> None:
    text = VALID.replace(
        "        path: PublicHolidays/2026/NO\n",
        "        path: PublicHolidays/2026/NO\n"
        "      write_disposition: append\n"
        "      primary_key: [date]\n",
    )
    source = load(write_manifest(tmp_path, text))
    resource = source.spec["resources"][0]
    assert resource["write_disposition"] == "append"
    assert resource["primary_key"] == ["date"]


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
def test_invalid_field_values_are_manifest_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ManifestError):
        load(write_manifest(tmp_path, text))
