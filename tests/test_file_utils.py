import os
import pandas as pd
import pytest

import utils.file_utils as file_utils
import utils.s3_utils as s3_mod


def test_get_controls_balances_partitions():
    df = pd.DataFrame({"control": range(13)})

    parts = file_utils.get_controls(df)

    assert len(parts) == 5
    assert sum(len(part) for part in parts) == len(df)
    sizes = [len(part) for part in parts if len(part) > 0]
    assert max(sizes) - min(sizes) <= 1


def test_extract_file_as_markdown_dispatch_pdf(monkeypatch, tmp_path):
    captured = {}

    def fake_pdf(path):
        captured["pdf"] = path
        return "pdf-md"

    monkeypatch.setattr(file_utils, "extract_pdf_as_markdown", fake_pdf)
    monkeypatch.setattr(file_utils, "extract_docx_as_markdown", lambda _: "docx-md")

    dummy_file = tmp_path / "doc.pdf"
    dummy_file.write_text("fake")

    result = file_utils.extract_file_as_markdown(dummy_file)

    assert result == "pdf-md"
    assert captured["pdf"] == str(dummy_file)


def test_extract_file_as_markdown_dispatch_docx(monkeypatch, tmp_path):
    captured = {}

    def fake_docx(path):
        captured["docx"] = path
        return "docx-md"

    monkeypatch.setattr(file_utils, "extract_pdf_as_markdown", lambda _: "pdf-md")
    monkeypatch.setattr(file_utils, "extract_docx_as_markdown", fake_docx)

    dummy_file = tmp_path / "doc.docx"
    dummy_file.write_text("fake")

    result = file_utils.extract_file_as_markdown(dummy_file)

    assert result == "docx-md"
    assert captured["docx"] == str(dummy_file)


def test_extract_file_as_markdown_rejects_unknown(tmp_path):
    dummy_file = tmp_path / "doc.txt"
    dummy_file.write_text("fake")

    with pytest.raises(ValueError):
        file_utils.extract_file_as_markdown(dummy_file)


def test_read_files_from_s3_with_cache_uses_cache_when_available(monkeypatch, tmp_path):
    """Test that cached extraction is used when available."""
    download_called = []
    monkeypatch.setattr(s3_mod, "s3_enabled", lambda: True, raising=False)
    monkeypatch.setattr(file_utils, "get_s3_object_etag", lambda key: "abc123", raising=False)
    monkeypatch.setattr(file_utils, "get_cached_extraction", lambda project, key: "Cached markdown", raising=False)
    monkeypatch.setattr(file_utils, "store_cached_extraction", lambda project, key, text: True, raising=False)
    monkeypatch.setattr(
        file_utils, "download_key_to_tempfile", lambda key: download_called.append(key) or None, raising=False
    )

    result = file_utils.read_files_from_s3_with_cache(["project/policy/file.pdf"], project="test-project")

    assert "Cached markdown" in result
    assert "file.pdf" in result
    assert not download_called  # Should not download when cache hit


def test_read_files_from_s3_with_cache_extracts_on_miss(monkeypatch, tmp_path):
    """Test that extraction happens and is cached when cache miss."""
    dummy_file = tmp_path / "test.pdf"
    dummy_file.write_text("fake pdf content")

    monkeypatch.setattr(s3_mod, "s3_enabled", lambda: True, raising=False)
    monkeypatch.setattr(file_utils, "get_s3_object_etag", lambda key: "abc123", raising=False)
    monkeypatch.setattr(file_utils, "get_cached_extraction", lambda project, key: None, raising=False)
    stored = []
    monkeypatch.setattr(
        file_utils,
        "store_cached_extraction",
        lambda project, key, text: stored.append((project, key, text)) or True,
        raising=False,
    )
    monkeypatch.setattr(file_utils, "download_key_to_tempfile", lambda key: str(dummy_file), raising=False)
    monkeypatch.setattr(file_utils, "extract_file_as_markdown", lambda path: "Extracted markdown", raising=False)

    result = file_utils.read_files_from_s3_with_cache(["project/policy/file.pdf"], project="test-project")

    assert "Extracted markdown" in result
    assert stored  # Should have stored in cache
    assert stored[0][0] == "test-project"
    assert stored[0][2] == "Extracted markdown"


def test_read_files_from_s3_with_cache_skips_cache_when_s3_disabled(monkeypatch, tmp_path):
    """Test that extraction happens even when S3 cache is disabled."""
    dummy_file = tmp_path / "test.pdf"
    dummy_file.write_text("fake pdf content")

    # Mock download in file_utils module (where it's imported)
    monkeypatch.setattr(s3_mod, "s3_enabled", lambda: False, raising=False)
    monkeypatch.setattr(file_utils, "download_key_to_tempfile", lambda key: str(dummy_file), raising=False)
    monkeypatch.setattr(file_utils, "extract_file_as_markdown", lambda path: "Extracted markdown", raising=False)

    result = file_utils.read_files_from_s3_with_cache(["project/policy/file.pdf"], project="test-project")

    assert "Extracted markdown" in result


def test_read_files_from_s3_with_cache_handles_multiple_files(monkeypatch, tmp_path):
    """Test that multiple files are processed correctly."""
    dummy_file1 = tmp_path / "test1.pdf"
    dummy_file1.write_text("fake pdf 1")
    dummy_file2 = tmp_path / "test2.pdf"
    dummy_file2.write_text("fake pdf 2")

    monkeypatch.setattr(s3_mod, "s3_enabled", lambda: True, raising=False)
    monkeypatch.setattr(file_utils, "get_s3_object_etag", lambda key: "hash123", raising=False)
    monkeypatch.setattr(file_utils, "get_cached_extraction", lambda project, key: "Cached", raising=False)
    monkeypatch.setattr(file_utils, "store_cached_extraction", lambda project, key, text: True, raising=False)

    result = file_utils.read_files_from_s3_with_cache(
        ["project/policy/file1.pdf", "project/policy/file2.pdf"], project="test-project"
    )

    assert "file1.pdf" in result
    assert "file2.pdf" in result
    assert "Cached" in result

