"""Object storage for profile pictures (ADR 0009): S3-compatible (SeaweedFS locally, S3 elsewhere).

Objects live at ``avatars/<user_id>/<random uuid>.webp`` in ``AVATAR_BUCKET``; the bucket allows
anonymous reads of ``avatars/`` only, so the URL (``AVATAR_PUBLIC_BASE_URL`` + key) is the
picture's address and its random part is what makes it unguessable. Only re-encoded WebP bytes
are ever stored (``app.services.avatars``).

Everything else talks to the ``AvatarStorage`` protocol, so tests use an in-memory fake (no
SeaweedFS). Any storage failure is ``StorageUnavailable``, whose message never contains endpoint
URLs or credentials.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

AVATAR_PREFIX = "avatars/"
DELETE_BATCH = 1000  # S3 DeleteObjects takes at most 1000 keys


class StorageUnavailable(Exception):
    """Object storage could not be reached or refused the request (or isn't configured)."""


class AvatarStorage(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None:
        """Store ``data`` at ``key``, replacing any object there."""

    def delete_prefix(self, prefix: str, keep: Collection[str] = ()) -> int:
        """Delete every object under ``prefix`` except those in ``keep``; how many were deleted.

        A full key as ``prefix`` deletes just that object (keys never prefix one another)."""


def user_prefix(user_id: object) -> str:
    return f"{AVATAR_PREFIX}{user_id}/"


class S3AvatarStorage:
    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    def _fail(self, action: str, exc: Exception) -> StorageUnavailable:
        code = exc.response.get("Error", {}).get("Code") if isinstance(exc, ClientError) else None
        # Type and S3 error code only: botocore messages can carry endpoint URLs.
        log.error("Avatar storage failed", extra={"action": action, "error": type(exc).__name__, "code": code})
        return StorageUnavailable(f"avatar storage failed ({action})")

    def put(self, key: str, data: bytes, content_type: str) -> None:
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
                # A key is never reused (a new upload gets a new uuid), so it can be cached forever.
                CacheControl="public, max-age=31536000, immutable",
            )
        except (BotoCoreError, ClientError) as exc:
            raise self._fail("put", exc) from exc

    def delete_prefix(self, prefix: str, keep: Collection[str] = ()) -> int:
        deleted = 0
        try:
            paginator = self._client.get_paginator("list_objects_v2")
            keys = [
                item["Key"]
                for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix)
                for item in page.get("Contents", [])
                if item["Key"] not in keep
            ]
            for start in range(0, len(keys), DELETE_BATCH):
                batch = keys[start : start + DELETE_BATCH]
                response = self._client.delete_objects(
                    Bucket=self._bucket, Delete={"Objects": [{"Key": k} for k in batch], "Quiet": True}
                )
                if response.get("Errors"):
                    raise StorageUnavailable("avatar storage failed (delete): some objects were not deleted")
                deleted += len(batch)
        except (BotoCoreError, ClientError) as exc:
            raise self._fail("delete", exc) from exc
        return deleted


# Tests set this to an in-memory fake (tests/conftest.py); nothing else should.
_override: AvatarStorage | None = None
_s3: S3AvatarStorage | None = None


def avatars_enabled() -> bool:
    settings = ConfigMapper.get()
    return bool(settings.AVATAR_BUCKET and settings.AVATAR_PUBLIC_BASE_URL)


def public_url(key: str) -> str:
    return f"{ConfigMapper.get().AVATAR_PUBLIC_BASE_URL.rstrip('/')}/{key}"


def get_avatar_storage() -> AvatarStorage | None:
    """The configured storage, or None when avatars are off (``AVATAR_BUCKET`` or
    ``AVATAR_PUBLIC_BASE_URL`` unset)."""
    global _s3
    if _override is not None:
        return _override
    if not avatars_enabled():
        return None
    if _s3 is None:
        settings = ConfigMapper.get()
        client = boto3.client(
            "s3",
            endpoint_url=settings.AVATAR_STORAGE_ENDPOINT_URL or None,  # None: AWS S3 itself
            region_name=settings.AVATAR_STORAGE_REGION,
            # None: boto3's own chain (env, instance role); never logged.
            aws_access_key_id=settings.AVATAR_STORAGE_ACCESS_KEY_ID or None,
            aws_secret_access_key=settings.AVATAR_STORAGE_SECRET_ACCESS_KEY or None,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},  # SeaweedFS needs it; works with S3 too
                connect_timeout=settings.AVATAR_STORAGE_TIMEOUT_SECONDS,
                read_timeout=settings.AVATAR_STORAGE_TIMEOUT_SECONDS,
                retries={"max_attempts": 2, "mode": "standard"},
            ),
        )
        _s3 = S3AvatarStorage(client, settings.AVATAR_BUCKET)
    return _s3
