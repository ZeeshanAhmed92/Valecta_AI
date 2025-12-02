
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Iterable, List, Optional

from extractors.pdf_extractor import extract_docx_as_markdown, extract_pdf_as_markdown
from src.config import SETTINGS
from utils.s3_utils import (
    clear_extraction_cache,
    download_key_to_tempfile,
    get_cached_extraction,
    get_s3_object_etag,
    s3_enabled,
    store_cached_extraction,
)


def extract_file_as_markdown(file_path: str | Path) -> str:
    """
    Convert a supported document into markdown, choosing the right extractor.
    """
    ext = Path(file_path).suffix.lower()
    if ext == ".pdf":
        return extract_pdf_as_markdown(str(file_path))
    if ext == ".docx":
        return extract_docx_as_markdown(str(file_path))
    raise ValueError(f"Unsupported file type: {ext}")


def read_files_by_path(file_paths: Iterable[str | Path]) -> str:
    """
    Sequentially convert provided files to markdown and concatenate the result.
    """
    all_markdown: List[str] = []

    for path in file_paths:
        try:
            markdown = extract_file_as_markdown(path)
            filename = Path(path).name
            all_markdown.append(f"## File: {filename}\n\n{markdown}")
        except Exception as exc:
            print(f"❌ Error processing {path}: {exc}")

    return "\n\n---\n\n".join(all_markdown)


def _compute_file_hash(file_path: str | Path) -> str:
    """Compute SHA-256 hash of file content for cache key."""
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def read_files_from_s3_with_cache(s3_keys: Iterable[str], project: Optional[str] = None) -> str:
    """
    Read files from S3 keys, using extraction cache when available.
    For each file:
    1. Get S3 object ETag (file hash)
    2. Check cache for extracted markdown
    3. If cache hit, use cached markdown
    4. If cache miss, download, extract, store in cache
    5. Combine all markdown and return
    """
    all_markdown: List[str] = []

    for s3_key in s3_keys:
        try:
            filename = Path(s3_key).name
            cache_key = None
            cached_markdown = None

            # Try to get file hash from S3 ETag for cache lookup
            if project and s3_enabled():
                etag = get_s3_object_etag(s3_key)
                if etag:
                    cache_key = etag
                    cached_markdown = get_cached_extraction(project, cache_key)

            if cached_markdown:
                # Cache hit - use cached extraction
                all_markdown.append(f"## File: {filename}\n\n{cached_markdown}")
            else:
                # Cache miss - download, extract, and cache
                temp_path = download_key_to_tempfile(s3_key)
                if not temp_path:
                    print(f"❌ Failed to download {s3_key}")
                    continue

                try:
                    markdown = extract_file_as_markdown(temp_path)

                    # Store in cache if we have project and S3
                    if project and s3_enabled():
                        # If we don't have ETag, compute hash from file
                        if not cache_key:
                            cache_key = _compute_file_hash(temp_path)
                        store_cached_extraction(project, cache_key, markdown)

                    all_markdown.append(f"## File: {filename}\n\n{markdown}")
                finally:
                    # Clean up temp file
                    try:
                        os.unlink(temp_path)
                    except OSError:
                        pass

        except Exception as exc:
            print(f"❌ Error processing {s3_key}: {exc}")

    return "\n\n---\n\n".join(all_markdown)


# def read_folder_and_join_markdown(folder_path, file_list=None):
#     all_markdown = []
#     normalized_file_list = set(os.path.normpath(f).lower() for f in file_list) if file_list else None

#     for root, _, files in os.walk(folder_path):
#         for filename in files:
#             ext = os.path.splitext(filename)[1].lower()
#             if ext not in [".pdf", ".docx"]:
#                 continue

#             file_path = os.path.join(root, filename)
#             relative_path = os.path.relpath(file_path, folder_path)
#             normalized_relative_path = os.path.normpath(relative_path).lower()

#             if normalized_file_list and normalized_relative_path not in normalized_file_list:
#                 continue

#             try:
#                 markdown = extract_file_as_markdown(file_path)
#                 all_markdown.append(f"## File: {relative_path}\n\n{markdown}")
#             except Exception as e:
#                 print(f"❌ Error processing {file_path}: {e}")

#     return "\n\n---\n\n".join(all_markdown)

# def read_folder_and_join_markdown_exclude(folder_path, exclude_file_list=None):
#     all_markdown = []
#     normalized_exclude_list = set(os.path.normpath(f).lower() for f in exclude_file_list) if exclude_file_list else set()

#     for root, _, files in os.walk(folder_path):
#         for filename in files:
#             ext = os.path.splitext(filename)[1].lower()
#             if ext not in [".pdf", ".docx"]:
#                 continue

#             file_path = os.path.join(root, filename)
#             relative_path = os.path.relpath(file_path, folder_path)
#             normalized_relative_path = os.path.normpath(relative_path).lower()

#             if normalized_relative_path in normalized_exclude_list:
#                 continue

#             try:
#                 markdown = extract_file_as_markdown(file_path)
#                 all_markdown.append(f"## File: {relative_path}\n\n{markdown}")
#             except Exception as e:
#                 print(f"❌ Error processing {file_path}: {e}")

#     return "\n\n---\n\n".join(all_markdown)


def get_controls(controls):
    """
    Split the controls dataframe into configurable batch sizes so we can
    parallelize LLM calls without overwhelming the API.
    """
    n = len(controls)
    batch_size = max(1, SETTINGS.clause_batch_size)

    batches = []
    for start in range(0, n, batch_size):
        end = min(start + batch_size, n)
        batches.append(controls.iloc[start:end].reset_index(drop=True))

    return batches or [controls.reset_index(drop=True)]