import json
from pathlib import Path
from shutil import copyfile
from zipfile import ZipFile

import pytest
import yaml
from generate import ROOT, discover, render_bundle

FIXTURE = Path(__file__).parent / "fixtures" / "second-report.yaml"
FIRST = ROOT / "config" / "bysykkel-weather.yaml"


def configurations(output):
    with ZipFile(output / "bundle.zip") as bundle:
        for entry in bundle.infolist():
            assert entry.date_time == (1980, 1, 1, 0, 0, 0)
        assets = {}
        for path in bundle.namelist():
            content = bundle.read(path)
            assets[path] = yaml.safe_load(content)
        return assets


def test_one_yaml_adds_a_private_report_and_bundle_is_deterministic(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    copyfile(FIRST, config / FIRST.name)
    copyfile(FIXTURE, config / FIXTURE.name)
    reports = discover(config)
    output = tmp_path / "output"
    render_bundle(reports, output)
    first = (output / "bundle.zip").read_bytes()
    render_bundle(reports, output)
    assert (output / "bundle.zip").read_bytes() == first
    assets = configurations(output)
    public = assets["reporting/dashboards/bysykkel_weather.yaml"]["uuid"]
    private = assets["reporting/dashboards/sample_hourly.yaml"]["uuid"]
    manifest = (output / "access.json").read_text()
    assert json.loads(manifest) == {public: True, private: False}
    assert "reporting/charts/sample_hourly_trips.yaml" in assets


def test_editing_title_slug_layout_and_access_preserves_identity(tmp_path):
    before = discover(ROOT / "config")
    render_bundle(before, tmp_path)
    original = configurations(tmp_path)
    config = tmp_path / "config"
    config.mkdir()
    definition = FIRST.read_text(encoding="utf-8")
    edited = yaml.safe_load(definition)
    edited.update(
        title="New title", slug="new-slug", layout=list(reversed(edited["layout"])), public=False
    )
    edited["charts"]["daily"]["title"] = "New chart title"
    content = yaml.safe_dump(edited)
    (config / FIRST.name).write_text(content, encoding="utf-8")
    reports = discover(config)
    render_bundle(reports, tmp_path)
    updated = configurations(tmp_path)
    assert {path: item.get("uuid") for path, item in updated.items()} == {
        path: item.get("uuid") for path, item in original.items()
    }
    dashboard = updated["reporting/dashboards/bysykkel_weather.yaml"]
    assert dashboard["slug"] == "new-slug"
    manifest = (tmp_path / "access.json").read_text()
    assert json.loads(manifest) == {dashboard["uuid"]: False}


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("metrics: [total]", "metrics: [unknown]", "unknown metrics"),
        ("by: day", "by: trips", "temporal"),
        ("[trips]", "[trips, trips]", "exactly once"),
        ("    column: day", "    column: missing", "unknown dataset column"),
    ],
)
def test_invalid_report_names_file_and_error(tmp_path, old, new, error):
    path = tmp_path / FIXTURE.name
    definition = FIXTURE.read_text(encoding="utf-8").replace(old, new)
    path.write_text(definition, encoding="utf-8")
    with pytest.raises(ValueError, match=rf"(?s)second-report.yaml:.*{error}"):
        discover(tmp_path)
