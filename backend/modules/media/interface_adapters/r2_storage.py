"""Cloudflare R2 object storage adapter — Layer 3 (ADR-004).

Implements :class:`ObjectStoragePort` using ``aioboto3``. R2 is
S3-compatible, so the standard S3 endpoint URL pattern works.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import aioboto3
from botocore.config import Config
from botocore.exceptions import ClientError

from core.config import Settings, get_settings

from ..use_cases.ports import ObjectHead, ObjectStoragePort, PresignedUpload


def _endpoint_url(account_id: str) -> str:
    """Build the R2 S3-compatible endpoint URL for the given account."""
    return f"https://{account_id}.r2.cloudflarestorage.com"


class R2ObjectStorage(ObjectStoragePort):
    """S3-compatible R2 client wrapping ``aioboto3`` (ADR-004).

    A fresh aioboto3 ``Session`` is cheap to construct, and each client is
    used inside an ``async with`` block to ensure the underlying connection
    pool is closed. We do not hold a long-lived client across requests; the
    session itself is reused.
    """

    def __init__(
        self,
        *,
        account_id: str,
        access_key_id: str,
        secret_access_key: str,
        bucket: str,
        region_name: str = "auto",
    ) -> None:
        """Wire the adapter with R2 credentials and target bucket.

        Args:
            account_id: Cloudflare account id (URL fragment).
            access_key_id: R2 access key.
            secret_access_key: R2 secret key.
            bucket: Target R2 bucket name.
            region_name: Boto requires a region; ``"auto"`` works for R2.
        """
        self._bucket = bucket
        self._endpoint = _endpoint_url(account_id)
        self._access_key_id = access_key_id
        self._secret_access_key = secret_access_key
        self._region = region_name
        self._session = aioboto3.Session()
        # Signature version 4 is required by R2 for presigned URLs.
        self._config = Config(signature_version="s3v4", s3={"addressing_style": "path"})

    def _client_ctx(self):  # noqa: ANN202 - returns aioboto3 client async context manager
        """Return a fresh aioboto3 S3 client context manager."""
        return self._session.client(
            "s3",
            endpoint_url=self._endpoint,
            aws_access_key_id=self._access_key_id,
            aws_secret_access_key=self._secret_access_key,
            region_name=self._region,
            config=self._config,
        )

    async def generate_presigned_upload_url(
        self,
        *,
        key: str,
        content_type: str,
        size_bytes: int,
        expires_in_seconds: int = 600,
    ) -> PresignedUpload:
        """Return a presigned ``PUT`` URL for direct-to-R2 upload."""
        async with self._client_ctx() as s3:
            url: str = await s3.generate_presigned_url(
                "put_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": key,
                    "ContentType": content_type,
                    "ContentLength": size_bytes,
                },
                ExpiresIn=expires_in_seconds,
                HttpMethod="PUT",
            )
        expires_at = datetime.now(UTC) + timedelta(seconds=expires_in_seconds)
        return PresignedUpload(
            url=url,
            key=key,
            expires_at=expires_at,
            headers={
                "Content-Type": content_type,
                "Content-Length": str(size_bytes),
            },
        )

    async def head_object(self, key: str) -> ObjectHead:
        """Return ``HEAD`` metadata for ``key`` (``exists=False`` on 404)."""
        async with self._client_ctx() as s3:
            try:
                resp = await s3.head_object(Bucket=self._bucket, Key=key)
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code in {"404", "NoSuchKey", "NotFound"}:
                    return ObjectHead(exists=False, size_bytes=None, content_type=None)
                raise
        return ObjectHead(
            exists=True,
            size_bytes=int(resp.get("ContentLength", 0)) or None,
            content_type=resp.get("ContentType"),
        )

    async def delete_object(self, key: str) -> None:
        """Best-effort delete; swallow 404."""
        async with self._client_ctx() as s3:
            try:
                await s3.delete_object(Bucket=self._bucket, Key=key)
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code in {"404", "NoSuchKey", "NotFound"}:
                    return
                raise


def build_r2_storage(settings: Settings | None = None) -> R2ObjectStorage:
    """Construct :class:`R2ObjectStorage` from application settings."""
    s = settings or get_settings()
    return R2ObjectStorage(
        account_id=s.r2_account_id,
        access_key_id=s.r2_access_key_id.get_secret_value(),
        secret_access_key=s.r2_secret_access_key.get_secret_value(),
        bucket=s.r2_bucket_name,
    )
