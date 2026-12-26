from datetime import datetime
from zoneinfo import ZoneInfo

from airflow.providers.cncf.kubernetes.operators.pod import KubernetesPodOperator
from airflow.providers.cncf.kubernetes.secret import Secret
from airflow.sdk import DAG, Asset
from kubernetes.client import V1LocalObjectReference

START_DATE = datetime.fromisoformat("2026-01-01")
START_DATE = START_DATE.replace(tzinfo=ZoneInfo("Europe/Oslo"))
POSTGRES_HOST = Secret(
    deploy_type="env",
    deploy_target="POSTGRES_HOST",
    secret="pg-app",
    key="host",
)
POSTGRES_PORT = Secret(
    deploy_type="env",
    deploy_target="POSTGRES_PORT",
    secret="pg-app",
    key="port",
)
POSTGRES_USER = Secret(
    deploy_type="env",
    deploy_target="POSTGRES_USER",
    secret="pg-app",
    key="username",
)
POSTGRES_PASSWORD = Secret(
    deploy_type="env",
    deploy_target="POSTGRES_PASSWORD",
    secret="pg-app",
    key="password",
)
POSTGRES_DB = Secret(
    deploy_type="env",
    deploy_target="POSTGRES_DB",
    secret="pg-app",
    key="dbname",
)

with DAG(
    dag_id="dbt_build",
    schedule=[
        Asset("holidays_transform"),
        Asset("stations_transform"),
        Asset("weather_transform"),
        Asset("trips_transform"),
    ],
    start_date=START_DATE,
    catchup=False,
    max_active_runs=1,
    tags=["dbt"],
):
    KubernetesPodOperator(
        task_id="dbt_run",
        name="dbt_build",
        namespace="platform",
        image="ghcr.io/omar-massfih/transformation:main",
        image_pull_policy="Always",
        image_pull_secrets=[V1LocalObjectReference(name="ghcr")],
        env_vars={"REPORTING_READER": "reporting_reader"},
        cmds=["dbt", "build", "--project-dir", ".", "--profiles-dir", "."],
        secrets=[
            POSTGRES_HOST,
            POSTGRES_PORT,
            POSTGRES_USER,
            POSTGRES_PASSWORD,
            POSTGRES_DB,
        ],
        get_logs=True,
        is_delete_operator_pod=True,
    )
