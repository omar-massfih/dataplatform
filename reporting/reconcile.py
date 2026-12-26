import json
from pathlib import Path
from zipfile import ZipFile

from sqlalchemy import Column, MetaData, Table, create_engine, select
from superset import db, security_manager
from superset.app import create_app
from superset_config import WAREHOUSE_URI

ROOT = Path(__file__).resolve().parent


def load_bundle():
    from superset.commands.dashboard.importers.v1 import ImportDashboardsCommand
    from superset.commands.importers.v1.utils import get_contents_from_bundle, load_configs

    with ZipFile(ROOT / "bundle.zip") as archive:
        contents = get_contents_from_bundle(archive)
    errors = []
    configs = load_configs(contents, ImportDashboardsCommand.schemas, {}, errors, {}, {}, {}, {})
    if errors:
        raise ValueError(errors)
    return configs


def assets(configs, prefix):
    return (config for path, config in configs.items() if path.startswith(prefix + "/"))


def check_warehouse(configs):
    engine = create_engine(WAREHOUSE_URI, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            verify_relations(conn, configs)
    finally:
        engine.dispose()


def verify_relations(conn, configs):
    metadata = MetaData()
    for dataset in assets(configs, "datasets"):
        table = declared_table(dataset, metadata)
        query = select(table).limit(0)
        conn.execute(query)


def declared_table(dataset, metadata):
    table = Table(dataset["table_name"], metadata, schema=dataset["schema"])
    for column in dataset["columns"]:
        field = Column(column["column_name"])
        table.append_column(field)
    return table


def import_assets(configs):
    from superset.commands.chart.importers.v1.utils import import_chart
    from superset.commands.dashboard.importers.v1.utils import (
        find_chart_uuids,
        import_dashboard,
        update_id_refs,
    )
    from superset.commands.database.importers.v1.utils import import_database
    from superset.commands.dataset.importers.v1.utils import import_dataset
    from superset.commands.utils import update_chart_config_dataset

    database_ids = {}
    for config in assets(configs, "databases"):
        config["sqlalchemy_uri"] = WAREHOUSE_URI
        database = import_database(config, overwrite=True, ignore_permissions=True)
        database_ids[str(database.uuid)] = database.id
    datasets = {}
    for config in assets(configs, "datasets"):
        config["database_id"] = database_ids[config["database_uuid"]]
        dataset = import_dataset(config, overwrite=True, ignore_permissions=True)
        datasets[str(dataset.uuid)] = {
            "datasource_id": dataset.id,
            "datasource_type": dataset.datasource_type,
            "datasource_name": dataset.table_name,
        }
    charts = {}
    for config in assets(configs, "charts"):
        config = update_chart_config_dataset(config, datasets[config["dataset_uuid"]])
        chart = import_chart(config, overwrite=True, ignore_permissions=True)
        charts[str(chart.uuid)] = chart
    chart_ids = {uuid: chart.id for uuid, chart in charts.items()}
    for config in assets(configs, "dashboards"):
        config = update_id_refs(config, chart_ids, datasets)
        dashboard = import_dashboard(config, overwrite=True, ignore_permissions=True)
        uuids = find_chart_uuids(config["position"])
        ordered = sorted(uuids)
        dashboard_charts = map(charts.__getitem__, ordered)
        dashboard.slices = list(dashboard_charts)


def reconcile_public_access(access):
    from superset.models.dashboard import Dashboard

    public = security_manager.find_role("Public")
    if public is None:
        raise RuntimeError("Superset Public role was not initialized")
    query = select(Dashboard)
    for dashboard in db.session.scalars(query):
        roles = list(dashboard.roles)
        if public in roles:
            roles.remove(public)
        if access.get(str(dashboard.uuid), False):
            roles.append(public)
        dashboard.roles = roles


def main():
    app = create_app()
    with app.app_context():
        configs = load_bundle()
        manifest = (ROOT / "access.json").read_text(encoding="utf-8")
        access = json.loads(manifest)
        check_warehouse(configs)
        import_assets(configs)
        reconcile_public_access(access)
        db.session.commit()


if __name__ == "__main__":
    main()
