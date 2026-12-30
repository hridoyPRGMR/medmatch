import asyncio
from pathlib import Path, PurePosixPath
from typing import Protocol
from uuid import uuid4

import boto3
from botocore.config import Config

from medmatch_api.config import Settings


class ObjectStorage(Protocol):
    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def presigned_url(self, key: str, expires_in: int = 300) -> str | None: ...


class LocalObjectStorage:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        relative_key = PurePosixPath(key)
        if relative_key.is_absolute() or "\\" in key or ".." in relative_key.parts:
            raise ValueError("Invalid private storage key")
        path = self.root.joinpath(*relative_key.parts).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Storage key escapes the private storage directory")
        return path

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        del content_type
        path = self._path(key)
        await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
        temporary_path = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        await asyncio.to_thread(temporary_path.write_bytes, data)
        await asyncio.to_thread(temporary_path.replace, path)

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    async def presigned_url(self, key: str, expires_in: int = 300) -> str | None:
        del key, expires_in
        return None


class S3ObjectStorage:
    def __init__(
        self,
        *,
        endpoint_url: str | None,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        region: str,
    ) -> None:
        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name=region,
            config=Config(signature_version="s3v4"),
        )

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(
            self.client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    async def get(self, key: str) -> bytes:
        response = await asyncio.to_thread(
            self.client.get_object, Bucket=self.bucket, Key=key
        )
        body = response["Body"]
        try:
            return await asyncio.to_thread(body.read)
        finally:
            await asyncio.to_thread(body.close)

    async def presigned_url(self, key: str, expires_in: int = 300) -> str:
        return await asyncio.to_thread(
            self.client.generate_presigned_url,
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_in,
        )


def create_storage(settings: Settings) -> ObjectStorage:
    if settings.storage_backend.lower() == "local":
        return LocalObjectStorage(settings.local_storage_dir)
    if settings.storage_backend.lower() == "s3":
        required = {
            "S3_BUCKET": settings.s3_bucket,
            "S3_ACCESS_KEY_ID": settings.s3_access_key_id,
            "S3_SECRET_ACCESS_KEY": settings.s3_secret_access_key,
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise ValueError(
                f"Missing required S3 storage settings: {', '.join(missing)}"
            )
        return S3ObjectStorage(
            endpoint_url=settings.s3_endpoint_url,
            bucket=settings.s3_bucket or "",
            access_key_id=settings.s3_access_key_id or "",
            secret_access_key=settings.s3_secret_access_key or "",
            region=settings.s3_region,
        )
    raise ValueError(f"Unsupported STORAGE_BACKEND: {settings.storage_backend}")
