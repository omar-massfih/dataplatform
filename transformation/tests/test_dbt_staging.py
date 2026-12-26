import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import psycopg2
import pytest

PROJECT = Path(__file__).resolve().parents[1]
ROWS = [("2026-05-17", "Syttende mai")]
STATION_ROWS = [("6026", "Test station")]
WEATHER_ROWS = [("SN18700:0", "2026-06-01T00:00:00+00:00")]
TRIP_ROWS = [("2026-01-01T04:25:39.455000+00:00", 463, 457, 1886)]
TRIP_COLUMNS = [
    "started_at",
    "ended_at",
    "duration",
    "start_station_id",
    "start_station_name",
    "start_station_description",
    "start_station_latitude",
    "start_station_longitude",
    "end_station_id",
    "end_station_name",
    "end_station_description",
    "end_station_latitude",
    "end_station_longitude",
    "valid_from",
    "valid_to",
]
WEATHER_COLUMNS = [
    "source_id",
    "reference_time",
    "observations",
    "valid_from",
    "valid_to",
]
WEATHER_OBSERVATIONS = (
    '[{"elementId":"air_temperature","value":7.2},'
    '{"elementId":"sum(precipitation_amount PT1H)","value":0.4},'
    '{"elementId":"wind_speed","value":3.1}]'
)
FCT_WEATHER_COLUMNS = [
    "source_id",
    "reference_time",
    "date",
    "air_temperature",
    "precipitation_amount",
    "wind_speed",
]
FCT_WEATHER_ROW = ("SN18700:0", "2026-06-01T00:00:00+00:00", "2026-06-01", 7.2, 0.4, 3.1)
FCT_TRIPS_COLUMNS = [
    "started_at",
    "ended_at",
    "date",
    "start_station_id",
    "end_station_id",
    "duration",
]
FCT_TRIPS_ROW = (
    "2026-01-01T04:25:39.455000+00:00",
    "2026-01-01T04:57:05.795000+00:00",
    "2026-01-01",
    "463",
    "457",
    1886,
)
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
OPEN_FROM = "2026-06-01T00:00:00+00:00"
CLOSED_TO = "2026-06-02T00:00:00+00:00"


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


def create_transform_tables(dbname: str) -> None:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("create schema holidays_transform")
            cursor.execute("create schema stations_transform")
            cursor.execute("create schema weather_transform")
            cursor.execute("create schema trips_transform")
            cursor.execute(
                "create table holidays_transform.public_holidays ("
                "date varchar not null, "
                "local_name varchar not null, "
                "valid_from timestamptz, "
                "valid_to timestamptz)"
            )
            cursor.execute(
                "create table stations_transform.stations ("
                "station_id varchar not null, "
                "name varchar not null, "
                "address varchar not null, "
                "capacity integer not null, "
                "cross_street varchar not null, "
                "is_virtual_station boolean not null, "
                "lat double precision not null, "
                "lon double precision not null, "
                "valid_from timestamptz, "
                "valid_to timestamptz)"
            )
            cursor.execute(
                "create table weather_transform.weather_observations ("
                "source_id varchar not null, "
                "reference_time timestamptz not null, "
                "observations varchar not null, "
                "valid_from timestamptz, "
                "valid_to timestamptz)"
            )
            cursor.execute(
                "create table trips_transform.trips ("
                "started_at timestamptz not null, "
                "ended_at timestamptz not null, "
                "duration bigint not null, "
                "start_station_id bigint not null, "
                "start_station_name varchar not null, "
                "start_station_description varchar not null, "
                "start_station_latitude double precision not null, "
                "start_station_longitude double precision not null, "
                "end_station_id bigint not null, "
                "end_station_name varchar not null, "
                "end_station_description varchar not null, "
                "end_station_latitude double precision not null, "
                "end_station_longitude double precision not null, "
                "valid_from timestamptz, "
                "valid_to timestamptz)"
            )
        conn.commit()


def insert_holiday(dbname: str, date: str, local_name: str, valid_to: str | None = None) -> None:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "insert into holidays_transform.public_holidays "
                "(date, local_name, valid_from, valid_to) values (%s, %s, %s, %s)",
                (date, local_name, OPEN_FROM, valid_to),
            )
        conn.commit()


def insert_station(
    dbname: str, name: str, valid_to: str | None = None, station_id: str = "6026"
) -> None:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "insert into stations_transform.stations ("
                "station_id, name, address, capacity, cross_street, "
                "is_virtual_station, lat, lon, valid_from, valid_to) "
                "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    station_id,
                    name,
                    "Testveien 1",
                    12,
                    "Testgata",
                    False,
                    59.9,
                    10.7,
                    OPEN_FROM,
                    valid_to,
                ),
            )
        conn.commit()


def insert_weather(dbname: str, valid_to: str | None = None) -> None:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "insert into weather_transform.weather_observations "
                "(source_id, reference_time, observations, valid_from, valid_to) "
                "values (%s, %s, %s, %s, %s)",
                (
                    "SN18700:0",
                    "2026-06-01T00:00:00+00:00",
                    WEATHER_OBSERVATIONS,
                    OPEN_FROM,
                    valid_to,
                ),
            )
        conn.commit()


def insert_trip(dbname: str, duration: int = 1886, valid_to: str | None = None) -> None:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "insert into trips_transform.trips ("
                "started_at, ended_at, duration, start_station_id, "
                "start_station_name, start_station_description, "
                "start_station_latitude, start_station_longitude, "
                "end_station_id, end_station_name, end_station_description, "
                "end_station_latitude, end_station_longitude, "
                "valid_from, valid_to) "
                "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    "2026-01-01 04:25:39.455000+00:00",
                    "2026-01-01 04:57:05.795000+00:00",
                    duration,
                    463,
                    "Schous plass trikkestopp",
                    "ved biblioteket",
                    59.920728,
                    10.759486,
                    457,
                    "Trondheimsveien",
                    "ved trikkestoppet",
                    59.923058,
                    10.771719,
                    OPEN_FROM,
                    valid_to,
                ),
            )
        conn.commit()


def seed_current_rows(dbname: str) -> None:
    create_transform_tables(dbname)
    insert_holiday(dbname, "2026-05-17", "Syttende mai")
    insert_station(dbname, "Test station")
    insert_weather(dbname)
    insert_trip(dbname)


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


def description_columns(cursor) -> list[str]:
    columns = []
    for item in cursor.description:
        columns.append(item[0])
    return columns


def station_staging_columns(dbname: str) -> list[str]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select * from staging.stg_stations__stations")
            return description_columns(cursor)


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
            return description_columns(cursor)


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
            return description_columns(cursor)


def fct_weather_row(dbname: str) -> tuple[object, ...]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "select source_id, reference_time, date, air_temperature, "
                "precipitation_amount, wind_speed from marts.fct_weather "
                "order by source_id, reference_time"
            )
            row = cursor.fetchone()
    if row is None:
        raise AssertionError("marts.fct_weather")
    (
        source_id,
        reference_time,
        date,
        air_temperature,
        precipitation_amount,
        wind_speed,
    ) = row
    return (
        str(source_id),
        reference_time.isoformat(),
        str(date),
        air_temperature,
        precipitation_amount,
        wind_speed,
    )


def fct_weather_columns(dbname: str) -> list[str]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select * from marts.fct_weather")
            return description_columns(cursor)


def trip_staging_rows(dbname: str) -> list[tuple[str, int, int, int]]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "select started_at, start_station_id, end_station_id, duration "
                "from staging.stg_trips__trips "
                "order by started_at, start_station_id, end_station_id"
            )
            rows = cursor.fetchall()
    staged = []
    for started_at, start_station_id, end_station_id, duration in rows:
        started = started_at.isoformat()
        staged.append((started, start_station_id, end_station_id, duration))
    return staged


def trip_staging_columns(dbname: str) -> list[str]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select * from staging.stg_trips__trips")
            return description_columns(cursor)


def seed_trip_stations(dbname: str) -> None:
    insert_station(dbname, "Schous plass trikkestopp", station_id="463")
    insert_station(dbname, "Trondheimsveien", station_id="457")


def fct_trips_row(dbname: str) -> tuple[object, ...]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "select started_at, ended_at, date, start_station_id, "
                "end_station_id, duration from marts.fct_trips "
                "order by started_at, start_station_id, end_station_id"
            )
            row = cursor.fetchone()
    if row is None:
        raise AssertionError("marts.fct_trips")
    (
        started_at,
        ended_at,
        date,
        start_station_id,
        end_station_id,
        duration,
    ) = row
    return (
        started_at.isoformat(),
        ended_at.isoformat(),
        str(date),
        str(start_station_id),
        str(end_station_id),
        duration,
    )


def fct_trips_columns(dbname: str) -> list[str]:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select * from marts.fct_trips")
            return description_columns(cursor)


def fct_trips_count(dbname: str) -> int:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select count(*) from marts.fct_trips")
            row = cursor.fetchone()
    if row is None:
        raise AssertionError("marts.fct_trips")
    return int(row[0])


def fct_weather_count(dbname: str) -> int:
    with connect(dbname) as conn:
        with conn.cursor() as cursor:
            cursor.execute("select count(*) from marts.fct_weather")
            row = cursor.fetchone()
    if row is None:
        raise AssertionError("marts.fct_weather")
    return int(row[0])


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


def test_staging_keeps_current_holiday_rows(tmp_path: Path, postgres_db: str) -> None:
    seed_current_rows(postgres_db)
    run_dbt(tmp_path)
    assert staging_rows(postgres_db) == ROWS


def test_staging_drops_closed_holiday_versions(tmp_path: Path, postgres_db: str) -> None:
    create_transform_tables(postgres_db)
    insert_holiday(postgres_db, "2026-05-17", "Syttende mai", CLOSED_TO)
    insert_holiday(postgres_db, "2026-05-17", "National day")
    insert_station(postgres_db, "Test station")
    insert_weather(postgres_db)
    insert_trip(postgres_db)
    run_dbt(tmp_path)
    assert staging_rows(postgres_db) == [("2026-05-17", "National day")]


def test_dim_date_marks_holiday_and_non_holiday(tmp_path: Path, postgres_db: str) -> None:
    seed_current_rows(postgres_db)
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


def test_dim_date_aggregates_two_holidays_on_one_date(tmp_path: Path, postgres_db: str) -> None:
    create_transform_tables(postgres_db)
    insert_holiday(postgres_db, "2026-05-17", "Syttende mai")
    insert_holiday(postgres_db, "2026-05-17", "Grunnlovsdag")
    insert_station(postgres_db, "Test station")
    insert_weather(postgres_db)
    insert_trip(postgres_db)
    run_dbt(tmp_path)
    holiday = dim_date_row(postgres_db, "2026-05-17")
    assert holiday[7:10] == (True, 2, "Grunnlovsdag, Syttende mai")


def test_staging_keeps_current_station_rows(tmp_path: Path, postgres_db: str) -> None:
    seed_current_rows(postgres_db)
    run_dbt(tmp_path)
    assert station_staging_rows(postgres_db) == STATION_ROWS
    assert station_staging_columns(postgres_db) == STATION_COLUMNS


def test_staging_drops_closed_station_versions(tmp_path: Path, postgres_db: str) -> None:
    create_transform_tables(postgres_db)
    insert_holiday(postgres_db, "2026-05-17", "Syttende mai")
    insert_station(postgres_db, "Test station", CLOSED_TO)
    insert_station(postgres_db, "Renamed station")
    insert_weather(postgres_db)
    insert_trip(postgres_db)
    run_dbt(tmp_path)
    assert station_staging_rows(postgres_db) == [("6026", "Renamed station")]


def test_dim_station_keeps_current_station(tmp_path: Path, postgres_db: str) -> None:
    seed_current_rows(postgres_db)
    run_dbt(tmp_path)
    assert dim_station_count(postgres_db) == 1
    assert dim_station_row(postgres_db) == DIM_STATION_ROW
    assert dim_station_columns(postgres_db) == DIM_STATION_COLUMNS


def test_dim_station_keeps_renamed_station(tmp_path: Path, postgres_db: str) -> None:
    create_transform_tables(postgres_db)
    insert_holiday(postgres_db, "2026-05-17", "Syttende mai")
    insert_station(postgres_db, "Test station", CLOSED_TO)
    insert_station(postgres_db, "Renamed station")
    insert_weather(postgres_db)
    insert_trip(postgres_db)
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


def test_staging_keeps_current_weather_rows(tmp_path: Path, postgres_db: str) -> None:
    seed_current_rows(postgres_db)
    run_dbt(tmp_path)
    assert weather_staging_rows(postgres_db) == WEATHER_ROWS
    assert weather_staging_columns(postgres_db) == WEATHER_COLUMNS


def test_staging_drops_closed_weather_versions(tmp_path: Path, postgres_db: str) -> None:
    create_transform_tables(postgres_db)
    insert_holiday(postgres_db, "2026-05-17", "Syttende mai")
    insert_station(postgres_db, "Test station")
    insert_weather(postgres_db, CLOSED_TO)
    insert_weather(postgres_db)
    insert_trip(postgres_db)
    run_dbt(tmp_path)
    assert weather_staging_rows(postgres_db) == WEATHER_ROWS


def test_fct_weather_joins_dim_date(tmp_path: Path, postgres_db: str) -> None:
    seed_current_rows(postgres_db)
    run_dbt(tmp_path)
    assert fct_weather_count(postgres_db) == 1
    assert fct_weather_row(postgres_db) == FCT_WEATHER_ROW
    assert fct_weather_columns(postgres_db) == FCT_WEATHER_COLUMNS


def test_fct_weather_drops_closed_weather_versions(tmp_path: Path, postgres_db: str) -> None:
    create_transform_tables(postgres_db)
    insert_holiday(postgres_db, "2026-05-17", "Syttende mai")
    insert_station(postgres_db, "Test station")
    insert_weather(postgres_db, CLOSED_TO)
    insert_weather(postgres_db)
    insert_trip(postgres_db)
    run_dbt(tmp_path)
    assert fct_weather_count(postgres_db) == 1
    assert fct_weather_row(postgres_db) == FCT_WEATHER_ROW


def test_staging_keeps_current_trip_rows(tmp_path: Path, postgres_db: str) -> None:
    seed_current_rows(postgres_db)
    run_dbt(tmp_path)
    assert trip_staging_rows(postgres_db) == TRIP_ROWS
    assert trip_staging_columns(postgres_db) == TRIP_COLUMNS


def test_staging_drops_closed_trip_versions(tmp_path: Path, postgres_db: str) -> None:
    create_transform_tables(postgres_db)
    insert_holiday(postgres_db, "2026-05-17", "Syttende mai")
    insert_station(postgres_db, "Test station")
    insert_weather(postgres_db)
    insert_trip(postgres_db, 1886, CLOSED_TO)
    insert_trip(postgres_db, 1900)
    run_dbt(tmp_path)
    current = [("2026-01-01T04:25:39.455000+00:00", 463, 457, 1900)]
    assert trip_staging_rows(postgres_db) == current


def test_fct_trips_joins_dim_date_and_dim_station(tmp_path: Path, postgres_db: str) -> None:
    seed_current_rows(postgres_db)
    seed_trip_stations(postgres_db)
    run_dbt(tmp_path)
    assert fct_trips_count(postgres_db) == 1
    assert fct_trips_row(postgres_db) == FCT_TRIPS_ROW
    assert fct_trips_columns(postgres_db) == FCT_TRIPS_COLUMNS


def test_fct_trips_drops_closed_trip_versions(tmp_path: Path, postgres_db: str) -> None:
    create_transform_tables(postgres_db)
    insert_holiday(postgres_db, "2026-05-17", "Syttende mai")
    insert_station(postgres_db, "Test station")
    insert_weather(postgres_db)
    insert_trip(postgres_db, 1886, CLOSED_TO)
    insert_trip(postgres_db, 1900)
    seed_trip_stations(postgres_db)
    run_dbt(tmp_path)
    current = (
        "2026-01-01T04:25:39.455000+00:00",
        "2026-01-01T04:57:05.795000+00:00",
        "2026-01-01",
        "463",
        "457",
        1900,
    )
    assert fct_trips_count(postgres_db) == 1
    assert fct_trips_row(postgres_db) == current

