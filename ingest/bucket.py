import os
from datetime import datetime
from fnmatch import fnmatch
from typing import NamedTuple

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from mypy_boto3_s3.client import S3Client

_BUCKET_URL = "DESTINATION__FILESYSTEM__BUCKET_URL"


class BucketError(Exception):
    pass


class Listed(NamedTuple):
    key: str
    modified_at: datetime


class Bucket:
    def __init__(self, url: str, name: str, client: S3Client) -> None:
        self.url = url
        self._name = name
        self._client = client

    def write(self, key: str, data: bytes) -> None:
        try:
            self._client.put_object(Bucket=self._name, Key=key.lstrip("/"), Body=data)
        except (BotoCoreError, ClientError) as err:
            raise BucketError(f"{self.url}: {err}") from err

    def read(self, key: str) -> bytes:
        try:
            response = self._client.get_object(Bucket=self._name, Key=key.lstrip("/"))
            return response["Body"].read()
        except (BotoCoreError, ClientError) as err:
            raise BucketError(f"{self.url}: {err}") from err

    def glob(self, pattern: str) -> list[str]:
        return [item.key for item in self.listed(pattern)]

    def listed(self, pattern: str) -> list[Listed]:
        prefix = pattern.split("*", 1)[0]
        items: list[Listed] = []
        token = None
        try:
            while True:
                if token is None:
                    response = self._client.list_objects_v2(Bucket=self._name, Prefix=prefix)
                else:
                    response = self._client.list_objects_v2(
                        Bucket=self._name,
                        Prefix=prefix,
                        ContinuationToken=token,
                    )

                for item in response.get("Contents", []):
                    key = item["Key"]
                    if fnmatch(key, pattern):
                        items.append(Listed(key, item["LastModified"]))

                if not response.get("IsTruncated"):
                    break
                token = response["NextContinuationToken"]
        except (BotoCoreError, ClientError) as err:
            raise BucketError(f"{self.url}: {err}") from err

        return sorted(items)


def open_bucket() -> Bucket:
    url = os.environ.get(_BUCKET_URL, "").strip()
    if not url:
        raise BucketError(f"expected {_BUCKET_URL}")

    name = _bucket_name(url)
    try:
        client = boto3.client("s3", config=Config(s3={"addressing_style": "path"}))
        client.head_bucket(Bucket=name)
    except (BotoCoreError, ClientError) as err:
        raise BucketError(f"{url}: {err}") from err

    return Bucket(url, name, client)


def _bucket_name(url: str) -> str:
    if not url.startswith("s3://"):
        raise BucketError(f"{url}: expected an s3:// URL")

    name = url.removeprefix("s3://").strip("/")
    if not name or "/" in name:
        raise BucketError(f"{url}: expected an s3:// URL")
    return name
