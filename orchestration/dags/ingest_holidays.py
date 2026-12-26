from datetime import datetime
from zoneinfo import ZoneInfo

from airflow.providers.cncf.kubernetes.operators.pod import KubernetesPodOperator
from airflow.providers.cncf.kubernetes.secret import Secret
from airflow.sdk import DAG, Asset
from kubernetes.client import V1LocalObjectReference

ASSET = Asset("holidays_transform")
START_DATE = datetime.fromisoformat("2026-01-01")
START_DATE = START_DATE.replace(tzinfo=ZoneInfo("Europe/Oslo"))
POSTGRES_URI = Secret(
    deploy_type="env",
    deploy_target="DESTINATION__POSTGRES__CREDENTIALS",
    secret="pg-app",
    key="uri",
)
FROST_CLIENT_ID = Secret(
    deploy_type="env",
    deploy_target="CREDENTIALS__USERNAME",
    secret="frost",
    key="FROST_CLIENT_ID",
)
GARAGE_ACCESS_KEY = Secret(
    deploy_type="env",
    deploy_target="DESTINATION__FILESYSTEM__CREDENTIALS__AWS_ACCESS_KEY_ID",
    secret="garage-s3",
    key="GARAGE_DEFAULT_ACCESS_KEY",
)
GARAGE_SECRET_KEY = Secret(
    deploy_type="env",
    deploy_target="DESTINATION__FILESYSTEM__CREDENTIALS__AWS_SECRET_ACCESS_KEY",
    secret="garage-s3",
    key="GARAGE_DEFAULT_SECRET_KEY",
)
GARAGE_SOURCE_ACCESS_KEY = Secret(
    deploy_type="env",
    deploy_target="SOURCES__FILESYSTEM__CREDENTIALS__AWS_ACCESS_KEY_ID",
    secret="garage-s3",
    key="GARAGE_DEFAULT_ACCESS_KEY",
)
GARAGE_SOURCE_SECRET_KEY = Secret(
    deploy_type="env",
    deploy_target="SOURCES__FILESYSTEM__CREDENTIALS__AWS_SECRET_ACCESS_KEY",
    secret="garage-s3",
    key="GARAGE_DEFAULT_SECRET_KEY",
)

with DAG(
    dag_id="ingest_holidays",
    schedule="0 3 2 1 *",
    start_date=START_DATE,
    catchup=False,
    tags=["ingestion"],
):
    KubernetesPodOperator(
        task_id="ingest",
        name="ingest_holidays",
        namespace="platform",
        image="ghcr.io/omar-massfih/ingestion:main",
        image_pull_policy="Always",
        image_pull_secrets=[V1LocalObjectReference(name="ghcr")],
        cmds=["python", "main.py", "source_config/holidays.yaml"],
        env_vars={
            "DESTINATION__FILESYSTEM__BUCKET_URL": "s3://ingest-landing",
            "DESTINATION__FILESYSTEM__CREDENTIALS__ENDPOINT_URL": "http://garage.platform.svc.cluster.local:3900",
            "SOURCES__FILESYSTEM__BUCKET_URL": "s3://ingest-landing",
            "SOURCES__FILESYSTEM__CREDENTIALS__ENDPOINT_URL": "http://garage.platform.svc.cluster.local:3900",
            "CREDENTIALS__PASSWORD": "",
        },
        secrets=[
            POSTGRES_URI,
            FROST_CLIENT_ID,
            GARAGE_ACCESS_KEY,
            GARAGE_SECRET_KEY,
            GARAGE_SOURCE_ACCESS_KEY,
            GARAGE_SOURCE_SECRET_KEY,
        ],
        outlets=[ASSET],
        get_logs=True,
        is_delete_operator_pod=True,
    )
