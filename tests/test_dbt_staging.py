import json
import os
import subprocess
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import boto3
import psycopg2
import pytest
from moto import mock_aws
from test_transform import HolidaysHandler, serve, write_manifest

from ingestion.extract import extract
from ingestion.load import load
from ingestion.manifest import load_manifest
from ingestion.transform import transform

PROJECT = Path(__file__).resolve().parents[1] / "transformation"
ROWS = [("2026-05-17", "Syttende mai")]
STATION_ROWS = [("6026", "Test station")]
WEATHER_ROWS = [("SN18700:0", "2026-06-01T00:00:00+00:00")]
WEATHER_COLUMNS = [
    "source_id",
    "reference_time",
    "valid_from",
    "valid_to",
]
STATION_COLUMNS = [
    "station_id",
    "name",
    "address",
    "capacity",
    "cross_street",
    "is_virtual_station",
    "lat",
    "lon",
    "valid_from",
    "valid_to",
]
DIM_STATION_COLUMNS = [
    "station_id",
    "name",
    "address",
    "capacity",
    "cross_street",
    "is_virtual_station",
    "lat",
    "lon",
]
DIM_STATION_ROW = (
    "6026",
    "Test station",
    "Testveien 1",
    12,
    "Testgata",
    False,
    59.9,
    10.7,
)


def postgres_settings() -> dict[str, str]:
    return {
        "host": os.environ.get("POSTGRES_HOST", "localhost"),
        "port": os.environ.get("POSTGRES_PORT", "5432"),
        "user": os.environ["POSTGRES_USER"],
        "password": os.environ["POSTGRES_PASSWORD"],
        "dbname": os.environ.get("POSTGRES_DB", "ingestion"),
    }


def database_name(tmp_path: Path) -> str:
    cleaned = []
    for char in tmp_path.name.lower():
        if char.isalnum():
            cleaned.append(char)
        else:
            cleaned.append("_")
    return "dbt_" + "".join(cleaned)


def connect(dbname: str):
    settings = postgres_settings()
    return psycopg2.connect(
        host=settings["host"],
        port=settings["port"],
        user=settings["user"],
        password=settings["password"],
        dbname=dbname,
    )


@pytest.fixture
def s3_bucket(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "s3://ingestion")
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="ingestion")
        yield


def write_stations_manifest(tmp_path: Path, base_url: str) -> str:
    path = tmp_path / "stations.yaml"
    path.write_text(
        f"""
apiVersion: ingestion.dataplatform/v1
kind: RestApi
metadata:
  name: stations
spec:
  client:
    base_url: {base_url}
    paginator: single_page
  resource_defaults:
    table_name: stations
    primary_key: station_id
  resources:
    - name: stations
      endpoint:
        path: station_information.json
        data_selector: data.stations
""",
        encoding="utf-8",
    )
    return str(path)


def write_weather_manifest(tmp_path: Path, base_url: str) -> str:
    path = tmp_path / "weather.yaml"
    path.write_text(
        f"""
apiVersion: ingestion.dataplatform/v1
kind: RestApi
metadata:
  name: weather
spec:
  client:
    base_url: {base_url}
    paginator: single_page
    auth: http_basic
  resource_defaults:
    table_name: weather_observations
    primary_key: [source_id, reference_time]
  resources:
    - name: oslo_hourly
      endpoint:
        path: observations/v0.jsonld
        data_selector: data
""",
        encoding="utf-8",
    )
    return str(path)


class StationsHandler(BaseHTTPRequestHandler):
    name = "Test station"

    def do_GET(self) -> None:
        body = json.dumps(
            {
                "data": {
                    "stations": [
                        {
                            "station_id": "6026",
                            "name": self.name,
                            "address": "Testveien 1",
                            "capacity": 12,
                            "cross_street": "Testgata",
                            "is_virtual_station": False,
                            "lat": 59.9,
                            "lon": 10.7,
                            "rental_uris": {
                                "android": "oslobysykkel://stations/6026",
                                "ios": "oslobysykkel://stations/6026",
                            },
                            "station_area": {
                                "type": "MultiPolygon",
                                "coordinates": [[[[10.7, 59.9]]]],
                            },
                        }
                    ]
                }
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


class WeatherHandler(BaseHTTPRequestHandler):
    temperature = 12.3

    def do_GET(self) -> None:
        body = json.dumps(
            {
                "data": [
                    {
                        "sourceId": "SN18700:0",
                        "referenceTime": "2026-06-01T00:00:00.000Z",
                        "observations": [
                            {
                                "elementId": "air_temperature",
                                "value": self.temperature,
                                "unit": "degC",
                            },
                            {
                                "elementId": "wind_speed",
                                "value": 3.1,
                                "unit": "m/s",
                            },
                        ],
                    }
                ]
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


class TwoHolidaysHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = json.dumps(
            [
                {"date": "2026-05-17", "localName": "Syttende mai"},
                {"date": "2026-05-17", "localName": "Grunnlovsdag"},
            ]
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def holidays_api() -> Iterator[str]:
    HolidaysHandler.local_name = "Syttende mai"
    yield from serve(HolidaysHandler)


@pytest.fixture
def two_holidays_api() -> Iterator[str]:
    yield from serve(TwoHolidaysHandler)


@pytest.fixture
def stations_api() -> Iterator[str]:
    StationsHandler.name = "Test station"
    yield from serve(StationsHandler)


@pytest.fixture
def weather_api() -> Iterator[str]:
    WeatherHandler.temperature = 12.3
    yield from serve(WeatherHandler)


@pytest.fixture
def weather_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CREDENTIALS__USERNAME", "client-id")
    monkeypatch.setenv("CREDENTIALS__PASSWORD", "")


@pytest.fixture
def postgres_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    name = database_name(tmp_path)
    admin = connect(postgres_settings()["dbname"])
    admin.autocommit = True
    with admin.cursor() as cursor:
        cursor.execute(f"drop database if exists {name}")
        cursor.execute(f"create database {name}")
    admin.close()

    settings = postgres_settings()
    monkeypatch.setenv("POSTGRES_HOST", settings["host"])
    monkeypatch.setenv("POSTGRES_PORT", settings["port"])
    monkeypatch.setenv("POSTGRES_USER", settings["user"])
    monkeypatch.setenv("POSTGRES_PASSWORD", settings["password"])
    monkeypatch.setenv("POSTGRES_DB", name)
    monkeypatch.setenv(
        "DESTINATION__POSTGRES__CREDENTIALS",
        "postgresql://"
        + settings["user"]
        + ":"
        + settings["password"]
        + "@"
        + settings["host"]
        + ":"
        + settings["port"]
        + "/"
        + name,
    )
    try:
        yield name
    finally:
        admin = connect(settings["dbname"])
        admin.autocommit = True
        with admin.cursor() as cursor:
            cursor.execute(
                "select pg_terminate_backend(pid) from pg_stat_activity "
                f"where datname = '{name}' and pid <> pg_backend_pid()"
            )
            cursor.execute(f"drop database if exists {name}")
        admin.close()


def run_dbt(tmp_path: Path) -> None:
    subprocess.run(
        [
            "dbt",
            "run",
            "--project-dir",
            str(PROJECT),
            "--profiles-dir",
            str(PROJECT),
            "--target-path",
            str(tmp_path / "target"),
            "--log-path",
            str(tmp_path / "logs"),
        ],
        check=True,
    )


def ingest_stations(tmp_path: Path, stations_api: str) -> None:
    source = load_manifest(write_stations_manifest(tmp_path, stations_api))
    extract(source)
    load(source)
    transform(source)


def ingest_weather(tmp_path: Path, weather_api: str) -> None:
    source = load_manifest(write_weather_manifest(tmp_path, weather_api))
    extract(source)
    load(source)
    transform(source)


def staging_rows(dbname: str) -> list[tuple[str, str]]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "select date, local_name from staging.stg_holidays__public_holidays "
                "order by date, local_name"
            )
            rows = cursor.fetchall()
    staged = []
    for date, local_name in rows:
        staged.append((str(date), str(local_name)))
    return staged


def dim_date_row(dbname: str, day: str) -> tuple[object, ...]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "select date, year, quarter, month, day, day_of_week, is_weekend, "
                "is_holiday, holiday_count, holiday_name, month_name, day_name "
                "from marts.dim_date where date = %s",
                (day,),
            )
            row = cursor.fetchone()
    if row is None:
        raise AssertionError(day)
    (
        date,
        year,
        quarter,
        month,
        day_of_month,
        day_of_week,
        is_weekend,
        is_holiday,
        holiday_count,
        holiday_name,
        month_name,
        day_name,
    ) = row
    return (
        str(date),
        year,
        quarter,
        month,
        day_of_month,
        day_of_week,
        is_weekend,
        is_holiday,
        holiday_count,
        holiday_name,
        month_name,
        day_name,
    )


def station_staging_rows(dbname: str) -> list[tuple[str, str]]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "select station_id, name from staging.stg_stations__stations "
                "order by station_id, name"
            )
            rows = cursor.fetchall()
    staged = []
    for station_id, name in rows:
        staged.append((str(station_id), str(name)))
    return staged


def station_staging_columns(dbname: str) -> list[str]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select * from staging.stg_stations__stations")
            columns = []
            for item in cursor.description:
                columns.append(item[0])
    return columns


def dim_station_row(dbname: str) -> tuple[object, ...]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "select station_id, name, address, capacity, cross_street, "
                "is_virtual_station, lat, lon from marts.dim_station "
                "order by station_id"
            )
            row = cursor.fetchone()
    if row is None:
        raise AssertionError("marts.dim_station")
    (
        station_id,
        name,
        address,
        capacity,
        cross_street,
        is_virtual_station,
        lat,
        lon,
    ) = row
    return (
        str(station_id),
        str(name),
        str(address),
        capacity,
        str(cross_street),
        is_virtual_station,
        lat,
        lon,
    )


def dim_station_columns(dbname: str) -> list[str]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select * from marts.dim_station")
            columns = []
            for item in cursor.description:
                columns.append(item[0])
    return columns


def weather_staging_rows(dbname: str) -> list[tuple[str, str]]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "select source_id, reference_time "
                "from staging.stg_weather__weather_observations "
                "order by source_id, reference_time"
            )
            rows = cursor.fetchall()
    staged = []
    for source_id, reference_time in rows:
        staged.append((str(source_id), reference_time.isoformat()))
    return staged


def weather_staging_columns(dbname: str) -> list[str]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select * from staging.stg_weather__weather_observations")
            columns = []
            for item in cursor.description:
                columns.append(item[0])
    return columns


def dim_station_count(dbname: str) -> int:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select count(*) from marts.dim_station")
            row = cursor.fetchone()
    if row is None:
        raise AssertionError("marts.dim_station")
    return int(row[0])


def dim_date_count(dbname: str) -> int:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select count(*) from marts.dim_date")
            row = cursor.fetchone()
    if row is None:
        raise AssertionError("marts.dim_date")
    return int(row[0])


def test_staging_keeps_current_holiday_rows(
    tmp_path: Path,
    holidays_api: str,
    stations_api: str,
    weather_api: str,
    weather_credentials: None,
    s3_bucket: None,
    postgres_db: str,
) -> None:
    source = load_manifest(write_manifest(tmp_path, "holidays", holidays_api))
    extract(source)
    load(source)
    transform(source)
    ingest_stations(tmp_path, stations_api)
    ingest_weather(tmp_path, weather_api)
    run_dbt(tmp_path)
    assert staging_rows(postgres_db) == ROWS


def test_staging_drops_closed_holiday_versions(
    tmp_path: Path,
    holidays_api: str,
    stations_api: str,
    weather_api: str,
    weather_credentials: None,
    s3_bucket: None,
    postgres_db: str,
) -> None:
    source = load_manifest(write_manifest(tmp_path, "holidays", holidays_api, primary_key="[date]"))
    extract(source)
    load(source)
    transform(source)
    HolidaysHandler.local_name = "National day"
    extract(source)
    load(source)
    transform(source)
    ingest_stations(tmp_path, stations_api)
    ingest_weather(tmp_path, weather_api)
    run_dbt(tmp_path)
    assert staging_rows(postgres_db) == [("2026-05-17", "National day")]


def test_dim_date_marks_holiday_and_non_holiday(
    tmp_path: Path,
    holidays_api: str,
    stations_api: str,
    weather_api: str,
    weather_credentials: None,
    s3_bucket: None,
    postgres_db: str,
) -> None:
    source = load_manifest(write_manifest(tmp_path, "holidays", holidays_api))
    extract(source)
    load(source)
    transform(source)
    ingest_stations(tmp_path, stations_api)
    ingest_weather(tmp_path, weather_api)
    run_dbt(tmp_path)
    holiday = dim_date_row(postgres_db, "2026-05-17")
    other = dim_date_row(postgres_db, "2026-05-18")
    assert dim_date_count(postgres_db) == 365
    assert holiday[:10] == (
        "2026-05-17",
        2026,
        2,
        5,
        17,
        7,
        True,
        True,
        1,
        "Syttende mai",
    )
    assert holiday[10]
    assert holiday[11]
    assert other[:10] == (
        "2026-05-18",
        2026,
        2,
        5,
        18,
        1,
        False,
        False,
        0,
        None,
    )


def test_dim_date_aggregates_two_holidays_on_one_date(
    tmp_path: Path,
    two_holidays_api: str,
    stations_api: str,
    weather_api: str,
    weather_credentials: None,
    s3_bucket: None,
    postgres_db: str,
) -> None:
    source = load_manifest(write_manifest(tmp_path, "holidays", two_holidays_api))
    extract(source)
    load(source)
    transform(source)
    ingest_stations(tmp_path, stations_api)
    ingest_weather(tmp_path, weather_api)
    run_dbt(tmp_path)
    holiday = dim_date_row(postgres_db, "2026-05-17")
    assert holiday[7:10] == (True, 2, "Grunnlovsdag, Syttende mai")


def test_staging_keeps_current_station_rows(
    tmp_path: Path,
    holidays_api: str,
    stations_api: str,
    weather_api: str,
    weather_credentials: None,
    s3_bucket: None,
    postgres_db: str,
) -> None:
    source = load_manifest(write_manifest(tmp_path, "holidays", holidays_api))
    extract(source)
    load(source)
    transform(source)
    ingest_stations(tmp_path, stations_api)
    ingest_weather(tmp_path, weather_api)
    run_dbt(tmp_path)
    assert station_staging_rows(postgres_db) == STATION_ROWS
    assert station_staging_columns(postgres_db) == STATION_COLUMNS


def test_staging_drops_closed_station_versions(
    tmp_path: Path,
    holidays_api: str,
    stations_api: str,
    weather_api: str,
    weather_credentials: None,
    s3_bucket: None,
    postgres_db: str,
) -> None:
    source = load_manifest(write_manifest(tmp_path, "holidays", holidays_api))
    extract(source)
    load(source)
    transform(source)
    ingest_stations(tmp_path, stations_api)
    StationsHandler.name = "Renamed station"
    ingest_stations(tmp_path, stations_api)
    ingest_weather(tmp_path, weather_api)
    run_dbt(tmp_path)
    assert station_staging_rows(postgres_db) == [("6026", "Renamed station")]


def test_dim_station_keeps_current_station(
    tmp_path: Path,
    holidays_api: str,
    stations_api: str,
    weather_api: str,
    weather_credentials: None,
    s3_bucket: None,
    postgres_db: str,
) -> None:
    source = load_manifest(write_manifest(tmp_path, "holidays", holidays_api))
    extract(source)
    load(source)
    transform(source)
    ingest_stations(tmp_path, stations_api)
    ingest_weather(tmp_path, weather_api)
    run_dbt(tmp_path)
    assert dim_station_count(postgres_db) == 1
    assert dim_station_row(postgres_db) == DIM_STATION_ROW
    assert dim_station_columns(postgres_db) == DIM_STATION_COLUMNS


def test_dim_station_keeps_renamed_station(
    tmp_path: Path,
    holidays_api: str,
    stations_api: str,
    weather_api: str,
    weather_credentials: None,
    s3_bucket: None,
    postgres_db: str,
) -> None:
    source = load_manifest(write_manifest(tmp_path, "holidays", holidays_api))
    extract(source)
    load(source)
    transform(source)
    ingest_stations(tmp_path, stations_api)
    StationsHandler.name = "Renamed station"
    ingest_stations(tmp_path, stations_api)
    ingest_weather(tmp_path, weather_api)
    run_dbt(tmp_path)
    renamed = (
        "6026",
        "Renamed station",
        "Testveien 1",
        12,
        "Testgata",
        False,
        59.9,
        10.7,
    )
    assert dim_station_count(postgres_db) == 1
    assert dim_station_row(postgres_db) == renamed


def test_staging_keeps_current_weather_rows(
    tmp_path: Path,
    holidays_api: str,
    stations_api: str,
    weather_api: str,
    weather_credentials: None,
    s3_bucket: None,
    postgres_db: str,
) -> None:
    source = load_manifest(write_manifest(tmp_path, "holidays", holidays_api))
    extract(source)
    load(source)
    transform(source)
    ingest_stations(tmp_path, stations_api)
    ingest_weather(tmp_path, weather_api)
    run_dbt(tmp_path)
    assert weather_staging_rows(postgres_db) == WEATHER_ROWS
    assert weather_staging_columns(postgres_db) == WEATHER_COLUMNS


def test_staging_drops_closed_weather_versions(
    tmp_path: Path,
    holidays_api: str,
    stations_api: str,
    weather_api: str,
    weather_credentials: None,
    s3_bucket: None,
    postgres_db: str,
) -> None:
    source = load_manifest(write_manifest(tmp_path, "holidays", holidays_api))
    extract(source)
    load(source)
    transform(source)
    ingest_stations(tmp_path, stations_api)
    ingest_weather(tmp_path, weather_api)
    WeatherHandler.temperature = 13.1
    ingest_weather(tmp_path, weather_api)
    run_dbt(tmp_path)
    assert weather_staging_rows(postgres_db) == WEATHER_ROWS
