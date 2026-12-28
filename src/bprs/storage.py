"""Read and write files in a local folder or in S3, with the same code."""

from pathlib import Path
from typing import Protocol

import boto3
from botocore.exceptions import ClientError


class Storage(Protocol):
    def path(self, key: str) -> str: ...
    def read(self, key: str) -> bytes: ...  # FileNotFoundError if it does not exist
    def write(self, key: str, content: bytes) -> None: ...


class LocalStorage:
    def __init__(self, root: str) -> None:
        self.root = Path(root)

    def path(self, key: str) -> str:
        return str(self.root / key)

    def read(self, key: str) -> bytes:
        return (self.root / key).read_bytes()

    def write(self, key: str, content: bytes) -> None:
        target = self.root / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


class S3Storage:
    def __init__(self, url: str) -> None:
        self.bucket, _, prefix = url.removeprefix("s3://").partition("/")
        self.prefix = prefix.strip("/")
        if not self.bucket or not self.prefix:
            raise ValueError("use s3://<bucket>/<env>, e.g. s3://my-bucket/dev")
        self.client = boto3.client("s3")

    def path(self, key: str) -> str:
        return f"s3://{self.bucket}/{self.prefix}/{key}"

    def read(self, key: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=f"{self.prefix}/{key}")
        except ClientError as error:
            if error.response["Error"]["Code"] == "NoSuchKey":
                raise FileNotFoundError(self.path(key)) from error
            raise
        return response["Body"].read()

    def write(self, key: str, content: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=f"{self.prefix}/{key}", Body=content)


def open_storage(location: str) -> Storage:
    return S3Storage(location) if location.startswith("s3://") else LocalStorage(location)
