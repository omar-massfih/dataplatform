from collections.abc import Iterator

import boto3
import pytest
from moto.server import ThreadedMotoServer


@pytest.fixture(scope="session")
def moto_server() -> Iterator[ThreadedMotoServer]:
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
    server.start()
    try:
        yield server
    finally:
        server.stop()


@pytest.fixture
def s3_bucket(moto_server: ThreadedMotoServer, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    host, port = moto_server.get_host_and_port()
    endpoint = f"http://{host}:{port}"
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ENDPOINT_URL", endpoint)
    monkeypatch.setenv("DESTINATION__FILESYSTEM__BUCKET_URL", "s3://ingestion")
    client = boto3.client("s3", region_name="us-east-1", endpoint_url=endpoint)
    buckets = client.list_buckets()["Buckets"]
    names = []
    for bucket in buckets:
        names.append(bucket["Name"])
    if "ingestion" not in names:
        client.create_bucket(Bucket="ingestion")
    _empty_bucket(client)
    yield


def _empty_bucket(client) -> None:
    listed = client.list_objects_v2(Bucket="ingestion")
    contents = listed.get("Contents")
    if not contents:
        return
    objects = []
    for item in contents:
        objects.append({"Key": item["Key"]})
    client.delete_objects(Bucket="ingestion", Delete={"Objects": objects})
