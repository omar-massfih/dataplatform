from collections import Counter
from pathlib import Path
from typing import Annotated, Literal, Self
from uuid import NAMESPACE_URL, uuid5
from zipfile import ZipFile, ZipInfo

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

ROOT = Path(__file__).resolve().parent
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]*$")]
ColumnType = Literal["INTEGER", "BIGINT", "NUMERIC", "TEXT", "BOOLEAN", "DATE", "TIMESTAMP"]


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)


class Dataset(Definition):
    schema_name: Literal["reporting"]
    table: Identifier
    time_column: Identifier | None = None
    columns: dict[Identifier, ColumnType] = Field(min_length=1)


class Metric(Definition):
    label: str
    sql: str


class Chart(Definition):
    title: str
    kind: Literal["table", "line"]
    metrics: list[Identifier] = Field(min_length=1)
    by: Identifier | None = None
    require: list[Identifier] = Field(default_factory=list)


class Filter(Definition):
    title: str
    kind: Literal["time", "select"]
    column: Identifier


class Report(Definition):
    id: Identifier
    title: str
    slug: Slug
    description: str = ""
    public: bool = False
    dataset: Dataset
    metrics: dict[Identifier, Metric] = Field(min_length=1)
    charts: dict[Identifier, Chart] = Field(min_length=1)
    filters: dict[Identifier, Filter]
    layout: list[Annotated[list[Identifier], Field(min_length=1, max_length=4)]] = Field(
        min_length=1
    )

    @model_validator(mode="after")
    def check_references(self) -> Self:
        layout = Counter(chart_id for row in self.layout for chart_id in row)
        names = self.charts.keys()
        chart_names = Counter(names)
        if layout != chart_names:
            raise ValueError("layout must include each chart exactly once")
        columns = self.dataset.columns
        time_column = self.dataset.time_column
        if time_column and columns.get(time_column) not in {"DATE", "TIMESTAMP"}:
            raise ValueError("dataset time_column must be a temporal column")
        for name, chart in self.charts.items():
            unknown_metrics = set(chart.metrics) - self.metrics.keys()
            if unknown_metrics:
                unknown = sorted(unknown_metrics)
                raise ValueError(f"chart {name}: unknown metrics {unknown}")
            used_columns = {chart.by, *chart.require} - {None}
            if used_columns - columns.keys():
                raise ValueError(f"chart {name}: unknown dataset column")
            if chart.kind == "line" and columns.get(chart.by or "") not in {"DATE", "TIMESTAMP"}:
                raise ValueError(f"chart {name}: line chart needs a temporal 'by' column")
        for name, dashboard_filter in self.filters.items():
            column_type = columns.get(dashboard_filter.column)
            if column_type is None:
                raise ValueError(f"filter {name}: unknown dataset column {dashboard_filter.column}")
            if dashboard_filter.kind == "time" and dashboard_filter.column != time_column:
                raise ValueError(f"filter {name}: time filter must use the dataset time_column")
        return self


def asset_id(key: str) -> str:
    identifier = uuid5(NAMESPACE_URL, f"https://superset.omarmassfih.no/reporting/{key}")
    return str(identifier)


def discover(config: Path) -> list[Report]:
    reports: list[Report] = []
    ids: set[str] = set()
    slugs: set[str] = set()
    datasets: dict[str, Dataset] = {}
    errors = []
    paths = config.glob("*.y*ml")
    for path in sorted(paths):
        try:
            raw = path.read_text(encoding="utf-8")
            definition = yaml.safe_load(raw)
            report = Report.model_validate(definition)
        except (ValidationError, yaml.YAMLError) as error:
            errors.append(f"{path}: {error}")
            continue
        if report.id in ids or report.slug in slugs:
            raise ValueError(f"{path}: duplicate report ID or slug")
        dataset = report.dataset
        if datasets.setdefault(dataset.table, dataset) != dataset:
            raise ValueError(f"{path}: conflicting columns for {dataset.table}")
        ids.add(report.id)
        slugs.add(report.slug)
        reports.append(report)
    if errors:
        message = "\n".join(errors)
        raise ValueError(message)
    return reports


def chart_params(report: Report, chart: Chart) -> dict:
    metrics = []
    for name in chart.metrics:
        metric = report.metrics[name]
        metrics.append(
            {
                "expressionType": "SQL",
                "sqlExpression": metric.sql,
                "label": metric.label,
                "optionName": name,
                "hasCustomLabel": True,
            }
        )
    params = {
        "metrics": metrics,
        "row_limit": 5000,
        "adhoc_filters": [],
        "time_range": "No filter",
        "granularity_sqla": report.dataset.time_column,
    }
    for column in chart.require:
        params["adhoc_filters"].append(
            {
                "expressionType": "SIMPLE",
                "clause": "WHERE",
                "subject": column,
                "operator": "IS NOT NULL",
                "comparator": None,
            }
        )
    if chart.kind == "table":
        grouping = []
        if chart.by:
            grouping.append(chart.by)
        params.update(
            query_mode="aggregate",
            groupby=grouping,
            order_desc=False,
            table_timestamp_format="%Y-%m-%d",
        )
    else:
        params.update(
            x_axis=chart.by,
            time_grain_sqla="P1D",
            groupby=[],
            show_legend=True,
            x_axis_time_format="%Y-%m-%d",
            tooltipTimeFormat="%Y-%m-%d",
            truncate_metric=False,
            y_axis_format=",.2f",
        )
    return params


def dashboard_filter(name: str, definition: Filter, dataset_uuid: str) -> dict:
    targets = [{}]
    if definition.kind == "select":
        targets = [{"datasetUuid": dataset_uuid, "column": {"name": definition.column}}]
    return {
        "id": f"NATIVE_FILTER-{name}",
        "name": definition.title,
        "filterType": f"filter_{definition.kind}",
        "type": "NATIVE_FILTER",
        "targets": targets,
        "controlValues": {"multiSelect": True, "enableEmptyFilter": False},
        "defaultDataMask": {"extraFormData": {}, "filterState": {}, "ownState": {}},
        "cascadeParentIds": [],
        "scope": {"rootPath": ["ROOT_ID"], "excluded": []},
    }


def dashboard_position(report: Report, charts: dict[str, dict]) -> dict:
    position = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
        "GRID_ID": {"id": "GRID_ID", "type": "GRID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": report.title}},
    }
    grid_rows = position["GRID_ID"]["children"]
    if report.description:
        grid_rows.append("ROW-description")
        position["ROW-description"] = {
            "id": "ROW-description",
            "type": "ROW",
            "children": ["MARKDOWN-description"],
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        position["MARKDOWN-description"] = {
            "id": "MARKDOWN-description",
            "type": "MARKDOWN",
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID", "ROW-description"],
            "meta": {"code": report.description, "width": 12, "height": 18},
        }
    for index, row in enumerate(report.layout):
        row_id = f"ROW-{index}"
        chart_nodes = add_chart_row(position, charts, row, row_id)
        grid_rows.append(row_id)
        position[row_id] = {
            "id": row_id,
            "type": "ROW",
            "children": chart_nodes,
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
    return position


def add_chart_row(
    position: dict, charts: dict[str, dict], row: list[str], row_id: str
) -> list[str]:
    nodes = []
    width = 12 // len(row)
    for name in row:
        node = f"CHART-{name}"
        chart = charts[name]
        position[node] = {
            "id": node,
            "type": "CHART",
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID", row_id],
            "meta": {
                "chartId": chart["number"],
                "sliceName": chart["title"],
                "uuid": chart["uuid"],
                "width": width,
                "height": 42,
            },
        }
        nodes.append(node)
    return nodes


def render_bundle(reports: list[Report], output: Path) -> None:
    env = Environment(
        loader=FileSystemLoader(ROOT / "templates"),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )
    files = {"metadata.yaml": env.get_template("metadata.yaml.j2").render()}
    database_uuid = asset_id("database/warehouse")
    files["databases/warehouse.yaml"] = env.get_template("database.yaml.j2").render(
        uuid=database_uuid
    )
    access: dict[str, bool] = {}
    for report in reports:
        dataset = report.dataset
        dataset_uuid = asset_id(f"dataset/{dataset.schema_name}/{dataset.table}")
        dataset_path = f"datasets/warehouse/{dataset.table}.yaml"
        files[dataset_path] = env.get_template("dataset.yaml.j2").render(
            dataset=dataset,
            uuid=dataset_uuid,
            database_uuid=database_uuid,
        )
        dashboard_uuid = render_dashboard(env, files, report, dataset_uuid)
        access[dashboard_uuid] = report.public
    output.mkdir(parents=True, exist_ok=True)
    entries = files.items()
    with ZipFile(output / "bundle.zip", "w") as bundle:
        for path, content in sorted(entries):
            entry = ZipInfo(f"reporting/{path}")
            bundle.writestr(entry, content)
    manifest = env.get_template("access.json.j2").render(access=access)
    (output / "access.json").write_text(manifest, encoding="utf-8", newline="\n")


def render_charts(env: Environment, files: dict, report: Report, dataset_uuid: str) -> dict:
    charts = {}
    template = env.get_template("chart.yaml.j2")
    chart_definitions = report.charts.items()
    for number, (name, definition) in enumerate(chart_definitions, start=1):
        params = chart_params(report, definition)
        viz_type = {"table": "table", "line": "echarts_timeseries_line"}[definition.kind]
        params["viz_type"] = viz_type
        chart = {
            "title": definition.title,
            "uuid": asset_id(f"{report.id}/chart/{name}"),
            "number": number,
            "dataset_uuid": dataset_uuid,
            "viz_type": viz_type,
            "params": params,
        }
        charts[name] = chart
        files[f"charts/{report.id}_{name}.yaml"] = template.render(chart)
    return charts


def render_dashboard(env: Environment, files: dict, report: Report, dataset_uuid: str) -> str:
    charts = render_charts(env, files, report, dataset_uuid)
    uuid = asset_id(f"{report.id}/dashboard")
    filters = []
    for name, definition in report.filters.items():
        native_filter = dashboard_filter(name, definition, dataset_uuid)
        filters.append(native_filter)
    position = dashboard_position(report, charts)
    template = env.get_template("dashboard.yaml.j2")
    files[f"dashboards/{report.id}.yaml"] = template.render(
        report=report,
        uuid=uuid,
        position=position,
        filters=filters,
    )
    return uuid


def main() -> None:
    reports = discover(ROOT / "config")
    render_bundle(reports, ROOT)


if __name__ == "__main__":
    main()
