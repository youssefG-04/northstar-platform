"""S3-compatible object storage (ADR-0009). SeaweedFS locally, S3 with SSE-KMS in cells. Every client call has
explicit timeouts; URLs are signed locally (no network) and short-lived."""

from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from django.conf import settings

MAX_DOWNLOAD_SECONDS = 300  # ADR-0009: signed download URLs live at most 5 minutes


@lru_cache(maxsize=4)
def _client(endpoint: str, region: str, access_key: str, secret_key: str) -> Any:
    return boto3.client(
        "s3",
        endpoint_url=endpoint or None,
        region_name=region,
        aws_access_key_id=access_key or None,
        aws_secret_access_key=secret_key or None,
        config=Config(
            signature_version="s3v4",
            connect_timeout=3,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
            s3={"addressing_style": "path"},
        ),
    )


def client() -> Any:
    return _client(
        settings.NS_S3_ENDPOINT_URL, settings.NS_S3_REGION, settings.NS_S3_ACCESS_KEY, settings.NS_S3_SECRET_KEY
    )


def bucket() -> str:
    return str(settings.NS_S3_BUCKET)


def _encryption() -> dict[str, str]:
    if not settings.NS_S3_SSE:
        return {}
    fields = {"x-amz-server-side-encryption": settings.NS_S3_SSE}
    if settings.NS_S3_KMS_KEY_ID:
        fields["x-amz-server-side-encryption-aws-kms-key-id"] = settings.NS_S3_KMS_KEY_ID
    return fields


def presigned_post(key: str, content_type: str, max_bytes: int) -> dict[str, Any]:
    """The browser uploads straight to S3. The policy pins the key, the type and the size range (ST-FILE-02)."""
    fields = {"Content-Type": content_type, **_encryption()}
    conditions: list[Any] = [{k: v} for k, v in fields.items()] + [["content-length-range", 1, max_bytes]]
    return dict(
        client().generate_presigned_post(
            bucket(), key, Fields=fields, Conditions=conditions, ExpiresIn=settings.NS_FILE_UPLOAD_SECONDS
        )
    )


def head(key: str) -> dict[str, Any] | None:
    try:
        return dict(client().head_object(Bucket=bucket(), Key=key))
    except client().exceptions.ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            return None
        raise


def read(key: str, limit: int) -> bytes:
    """At most limit + 1 bytes: one byte more than allowed is enough to prove the object is too large."""
    response = client().get_object(Bucket=bucket(), Key=key, Range=f"bytes=0-{limit}")
    return bytes(response["Body"].read())


def presigned_download(key: str, filename: str, content_type: str, seconds: int) -> str:
    """Always an attachment (ST-FILE-04); untrusted types are served as application/octet-stream."""
    from urllib.parse import quote

    disposition = f"attachment; filename*=UTF-8''{quote(filename)}"
    return str(
        client().generate_presigned_url(
            "get_object",
            Params={
                "Bucket": bucket(),
                "Key": key,
                "ResponseContentDisposition": disposition,
                "ResponseContentType": content_type,
            },
            ExpiresIn=min(seconds, MAX_DOWNLOAD_SECONDS),
        )
    )


def stream(key: str) -> Any | None:
    """The object's body, read in chunks (iter_chunks), or None when it is missing. Exports copy files this way,
    without holding them in memory."""
    try:
        return client().get_object(Bucket=bucket(), Key=key)["Body"]
    except client().exceptions.ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            return None
        raise


def upload(key: str, path: str, content_type: str) -> None:
    """A file the server built (an organization export), encrypted like the browser's uploads."""
    extra = {"ContentType": content_type}
    encryption = _encryption()
    if encryption:
        extra["ServerSideEncryption"] = encryption["x-amz-server-side-encryption"]
        if "x-amz-server-side-encryption-aws-kms-key-id" in encryption:
            extra["SSEKMSKeyId"] = encryption["x-amz-server-side-encryption-aws-kms-key-id"]
    client().upload_file(path, bucket(), key, ExtraArgs=extra)


def delete(key: str) -> None:
    client().delete_object(Bucket=bucket(), Key=key)
