"""
S3 helper utilities for securely storing and retrieving uploaded documents.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import IO, List, Optional
import os
import re
import tempfile

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from sentry_sdk import capture_exception

from src.config import SETTINGS

_s3_client = None


def s3_enabled() -> bool:
    return bool(SETTINGS.s3_bucket)


def _get_client():
    global _s3_client
    if _s3_client is not None:
        return _s3_client

    kwargs = {"region_name": SETTINGS.aws_region}
    if SETTINGS.aws_access_key_id and SETTINGS.aws_secret_access_key:
        kwargs["aws_access_key_id"] = SETTINGS.aws_access_key_id
        kwargs["aws_secret_access_key"] = SETTINGS.aws_secret_access_key
        if SETTINGS.aws_session_token:
            kwargs["aws_session_token"] = SETTINGS.aws_session_token

    _s3_client = boto3.client("s3", **kwargs)
    return _s3_client


def upload_project_file(project: str, category: str, local_path: str, filename: str) -> Optional[str]:
    if not s3_enabled():
        return None
    client = _get_client()
    key = f"{project}/{category}/{filename}"
    try:
        client.upload_file(
            local_path,
            SETTINGS.s3_bucket,
            key,
            ExtraArgs={"ServerSideEncryption": "AES256"},
        )
        return key
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return None


def upload_project_fileobj(project: str, category: str, fileobj: IO[bytes], filename: str) -> Optional[str]:
    if not s3_enabled():
        return None
    client = _get_client()
    key = f"{project}/{category}/{filename}"
    try:
        client.upload_fileobj(
            fileobj,
            SETTINGS.s3_bucket,
            key,
            ExtraArgs={"ServerSideEncryption": "AES256"},
        )
        return key
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return None


@dataclass
class S3File:
    key: str
    project: str
    category: str
    filename: str
    size: int
    last_modified: str


def list_project_files(project: str) -> List[S3File]:
    if not s3_enabled():
        return []
    client = _get_client()
    prefix = f"{project}/"
    results: List[S3File] = []

    paginator = client.get_paginator("list_objects_v2")
    try:
        for page in paginator.paginate(Bucket=SETTINGS.s3_bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                key = obj.get("Key")
                if not key or key.endswith("/"):
                    continue
                parts = key.split("/")
                category = parts[1] if len(parts) >= 3 else ""
                filename = parts[-1]
                results.append(
                    S3File(
                        key=key,
                        project=project,
                        category=category,
                        filename=filename,
                        size=obj.get("Size", 0),
                        last_modified=obj.get("LastModified").strftime("%Y-%m-%d %H:%M")
                        if obj.get("LastModified")
                        else "",
                    )
                )
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return []

    return results


def download_key_to_tempfile(key: str) -> Optional[str]:
    if not s3_enabled():
        return None
    client = _get_client()
    suffix = os.path.splitext(key)[1]
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp_path = tmp.name
    tmp.close()
    try:
        with open(tmp_path, "wb") as fh:
            client.download_fileobj(SETTINGS.s3_bucket, key, fh)
        return tmp_path
    except (BotoCoreError, ClientError) as exc:
        os.unlink(tmp_path)
        capture_exception(exc)
        return None


def delete_project_keys(keys: List[str]) -> None:
    if not s3_enabled() or not keys:
        return
    client = _get_client()
    chunks = [keys[i : i + 1000] for i in range(0, len(keys), 1000)]
    for chunk in chunks:
        try:
            client.delete_objects(
                Bucket=SETTINGS.s3_bucket,
                Delete={"Objects": [{"Key": key} for key in chunk]},
            )
        except (BotoCoreError, ClientError) as exc:
            capture_exception(exc)
            continue


def generate_download_url(key: str, expires_in: int = 900) -> Optional[str]:
    if not s3_enabled():
        return None
    client = _get_client()
    try:
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": SETTINGS.s3_bucket, "Key": key},
            ExpiresIn=expires_in,
        )
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return None


def get_cached_translation(project: str, cache_key: str) -> Optional[str]:
    """
    Retrieve a cached translation from S3.
    Returns the cached text if found, None otherwise.
    """
    if not s3_enabled() or not project:
        return None
    client = _get_client()
    key = f"{project}/cache/translated/{cache_key}.txt"
    try:
        response = client.get_object(Bucket=SETTINGS.s3_bucket, Key=key)
        return response["Body"].read().decode("utf-8")
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "NoSuchKey":
            return None
        capture_exception(exc)
        return None
    except (BotoCoreError, UnicodeDecodeError) as exc:
        capture_exception(exc)
        return None


def store_cached_translation(project: str, cache_key: str, translated_text: str) -> bool:
    """
    Store a translated text in S3 cache.
    Returns True if successful, False otherwise.
    """
    if not s3_enabled() or not project:
        return False
    client = _get_client()
    key = f"{project}/cache/translated/{cache_key}.txt"
    try:
        client.put_object(
            Bucket=SETTINGS.s3_bucket,
            Key=key,
            Body=translated_text.encode("utf-8"),
            ServerSideEncryption="AES256",
        )
        return True
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return False


def clear_translation_cache(project: str) -> int:
    """
    Delete all cached translations for a project.
    Returns the number of keys deleted.
    """
    if not s3_enabled() or not project:
        return 0
    client = _get_client()
    prefix = f"{project}/cache/translated/"
    keys_to_delete = []
    try:
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=SETTINGS.s3_bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                key = obj.get("Key")
                if key and not key.endswith("/"):
                    keys_to_delete.append(key)
        if keys_to_delete:
            chunks = [keys_to_delete[i : i + 1000] for i in range(0, len(keys_to_delete), 1000)]
            for chunk in chunks:
                try:
                    client.delete_objects(
                        Bucket=SETTINGS.s3_bucket,
                        Delete={"Objects": [{"Key": key} for key in chunk]},
                    )
                except (BotoCoreError, ClientError) as exc:
                    capture_exception(exc)
        return len(keys_to_delete)
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return 0


def get_s3_object_etag(key: str) -> Optional[str]:
    """
    Get the ETag (MD5 hash) of an S3 object.
    Returns None if object doesn't exist or error occurs.
    """
    if not s3_enabled():
        return None
    client = _get_client()
    try:
        response = client.head_object(Bucket=SETTINGS.s3_bucket, Key=key)
        etag = response.get("ETag", "").strip('"')
        return etag if etag else None
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return None


def get_cached_extraction(project: str, cache_key: str) -> Optional[str]:
    """
    Retrieve cached extracted markdown from S3.
    Returns the cached markdown if found, None otherwise.
    """
    if not s3_enabled() or not project:
        return None
    client = _get_client()
    key = f"{project}/cache/extracted/{cache_key}.md"
    try:
        response = client.get_object(Bucket=SETTINGS.s3_bucket, Key=key)
        return response["Body"].read().decode("utf-8")
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "NoSuchKey":
            return None
        capture_exception(exc)
        return None
    except (BotoCoreError, UnicodeDecodeError) as exc:
        capture_exception(exc)
        return None


def store_cached_extraction(project: str, cache_key: str, markdown: str) -> bool:
    """
    Store extracted markdown in S3 cache.
    Returns True if successful, False otherwise.
    """
    if not s3_enabled() or not project:
        return False
    client = _get_client()
    key = f"{project}/cache/extracted/{cache_key}.md"
    try:
        client.put_object(
            Bucket=SETTINGS.s3_bucket,
            Key=key,
            Body=markdown.encode("utf-8"),
            ServerSideEncryption="AES256",
        )
        return True
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return False


def upload_report_file(project: str, version: str, local_path: str, filename: str) -> Optional[str]:
    """
    Upload a report file to S3 in a versioned directory.
    
    Args:
        project: Project/company name
        version: Semantic version (e.g., "0.0.0", "1.2.3")
        local_path: Local file path to upload
        filename: Name of the file (e.g., "summary.pdf")
    
    Returns:
        S3 key if successful, None otherwise
    """
    if not s3_enabled():
        return None
    client = _get_client()
    key = f"{project}/reports/v{version}/{filename}"
    try:
        client.upload_file(
            local_path,
            SETTINGS.s3_bucket,
            key,
            ExtraArgs={"ServerSideEncryption": "AES256"},
        )
        return key
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return None


def upload_report_fileobj(project: str, version: str, fileobj: IO[bytes], filename: str) -> Optional[str]:
    """
    Upload a report file from file object to S3 in a versioned directory.
    
    Args:
        project: Project/company name
        version: Semantic version (e.g., "0.0.0", "1.2.3")
        fileobj: File-like object to upload
        filename: Name of the file (e.g., "summary.pdf")
    
    Returns:
        S3 key if successful, None otherwise
    """
    if not s3_enabled():
        return None
    client = _get_client()
    key = f"{project}/reports/v{version}/{filename}"
    try:
        fileobj.seek(0)
        client.upload_fileobj(
            fileobj,
            SETTINGS.s3_bucket,
            key,
            ExtraArgs={"ServerSideEncryption": "AES256"},
        )
        return key
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return None


def list_report_versions(project: str) -> List[str]:
    """
    List all report versions for a project.
    
    Args:
        project: Project/company name
    
    Returns:
        List of version strings sorted in descending order (latest first)
        (e.g., ["1.0.0", "0.0.1", "0.0.0"])
    """
    if not s3_enabled():
        return []
    client = _get_client()
    prefix = f"{project}/reports/"
    versions = set()
    
    try:
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=SETTINGS.s3_bucket, Prefix=prefix, Delimiter="/"):
            # Get common prefixes (version directories)
            for prefix_info in page.get("CommonPrefixes", []):
                prefix_path = prefix_info.get("Prefix", "")
                # Extract version from path like "project/reports/v0.0.0/"
                match = re.search(r"/v(\d+\.\d+\.\d+)/", prefix_path)
                if match:
                    versions.add(match.group(1))
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
    
    # Sort in descending order (latest first) so versions[0] is the latest
    sorted_versions = sorted(versions, key=lambda v: tuple(map(int, v.split("."))), reverse=True)
    return sorted_versions


def list_report_files(project: str, version: str) -> List[S3File]:
    """
    List all report files for a specific version.
    
    Args:
        project: Project/company name
        version: Semantic version (e.g., "0.0.0")
    
    Returns:
        List of S3File objects
    """
    if not s3_enabled():
        return []
    client = _get_client()
    prefix = f"{project}/reports/v{version}/"
    results: List[S3File] = []
    
    paginator = client.get_paginator("list_objects_v2")
    try:
        for page in paginator.paginate(Bucket=SETTINGS.s3_bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                key = obj.get("Key")
                if not key or key.endswith("/"):
                    continue
                filename = key.split("/")[-1]
                results.append(
                    S3File(
                        key=key,
                        project=project,
                        category="report",
                        filename=filename,
                        size=obj.get("Size", 0),
                        last_modified=obj.get("LastModified").strftime("%Y-%m-%d %H:%M")
                        if obj.get("LastModified")
                        else "",
                    )
                )
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return []
    
    return results


def clear_extraction_cache(project: str) -> int:
    """
    Delete all cached extractions for a project.
    Returns the number of keys deleted.
    """
    if not s3_enabled() or not project:
        return 0
    client = _get_client()
    prefix = f"{project}/cache/extracted/"
    keys_to_delete = []
    try:
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=SETTINGS.s3_bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                key = obj.get("Key")
                if key and not key.endswith("/"):
                    keys_to_delete.append(key)
        if keys_to_delete:
            chunks = [keys_to_delete[i : i + 1000] for i in range(0, len(keys_to_delete), 1000)]
            for chunk in chunks:
                try:
                    client.delete_objects(
                        Bucket=SETTINGS.s3_bucket,
                        Delete={"Objects": [{"Key": key} for key in chunk]},
                    )
                except (BotoCoreError, ClientError) as exc:
                    capture_exception(exc)
        return len(keys_to_delete)
    except (BotoCoreError, ClientError) as exc:
        capture_exception(exc)
        return 0

