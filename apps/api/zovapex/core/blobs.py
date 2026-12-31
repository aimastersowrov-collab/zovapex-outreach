"""Where pictures are kept: a folder for one machine, or any S3-compatible bucket."""

from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from zovapex.core.config import get_settings


class BlobStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    def get(self, key: str) -> bytes | None: ...


class FolderStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError("key leaves the storage folder")
        return path

    def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes | None:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError:
            return None


class S3Store:
    """Signs in the way AWS tools do: AWS_ACCESS_KEY_ID and so on, or the machine's role."""

    def __init__(self, bucket: str, endpoint_url: str, region: str) -> None:
        import boto3
        from botocore.config import Config

        self._bucket = bucket
        self._client: Any = boto3.client(
            "s3",
            endpoint_url=endpoint_url or None,
            region_name=region or None,
            config=Config(connect_timeout=5, read_timeout=15, retries={"max_attempts": 3}),
        )

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self._client.put_object(Bucket=self._bucket, Key=key, Body=data, ContentType=content_type)

    def get(self, key: str) -> bytes | None:
        try:
            body = self._client.get_object(Bucket=self._bucket, Key=key)["Body"]
        except self._client.exceptions.NoSuchKey:
            return None
        return bytes(body.read())


@lru_cache
def get_store() -> BlobStore:
    settings = get_settings()
    if settings.storage_bucket:
        return S3Store(
            settings.storage_bucket, settings.storage_endpoint_url, settings.storage_region
        )
    return FolderStore(Path(settings.storage_folder))
