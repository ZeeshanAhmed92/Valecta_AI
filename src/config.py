"""
Centralized configuration primitives for the Valecta AI Auditor app.

This module exposes strongly-typed helpers for filesystem paths and runtime
settings so the rest of the codebase can avoid hard-coded relative strings.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Tuple, List

from dotenv import load_dotenv

# Ensure environment variables (e.g., OPENAI_API_KEY) are available project-wide.
load_dotenv()


@dataclass(frozen=True)
class AppPaths:
    """Convenience wrapper around commonly accessed project directories."""

    base_dir: Path = Path(__file__).resolve().parents[1]

    @property
    def data_dir(self) -> Path:
        return self.base_dir / "data"

    @property
    def output_dir(self) -> Path:
        return self.base_dir / "outputs"

    @property
    def companies_file(self) -> Path:
        return self.data_dir / "companies.json"

    @property
    def controls_file(self) -> Path:
        return self.data_dir / "ISO_27001_2022_Controls_List.json"

    @property
    def uploaded_files_ledger(self) -> Path:
        return self.data_dir / "uploaded_files.json"

    @property
    def summary_template(self) -> Path:
        return self.data_dir / "ISO 27001 - Valecta - Template - Report.docx"

    @property
    def branding_image(self) -> Path:
        return self.data_dir / "valecta.jpg"

    @property
    def logo_image(self) -> Path:
        return self.data_dir / "Valecta_logo.jpg"


PATHS: Final = AppPaths()


@dataclass(frozen=True)
class AppSettings:
    """Runtime settings sourced from environment variables."""

    max_upload_bytes: int = int(os.getenv("MAX_UPLOAD_BYTES", 20 * 1024 * 1024))  # 20 MB default
    allowed_mime_types: Tuple[str, ...] = (
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    upload_retention_hours: int = int(os.getenv("UPLOAD_RETENTION_HOURS", 24 * 7))  # one week
    google_client_id: str = os.getenv("GOOGLE_CLIENT_ID", "")
    google_client_secret: str = os.getenv("GOOGLE_CLIENT_SECRET", "")
    google_redirect_uri: str = os.getenv("GOOGLE_REDIRECT_URI", "")
    allowed_google_domains: Tuple[str, ...] = tuple(
        d.strip().lower() for d in os.getenv("ALLOWED_GOOGLE_DOMAINS", "").split(",") if d.strip()
    )
    sentry_dsn: str = os.getenv("SENTRY_DSN", "")
    sentry_traces_sample_rate: float = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.2"))
    deployment_env: str = os.getenv("APP_ENV", "development")
    release: str = os.getenv("APP_RELEASE", "local")
    openrouter_api_key: str = os.getenv("OPENROUTER_API_KEY", os.getenv("OPENAI_API_KEY", ""))
    openrouter_base_url: str = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    openrouter_primary_model: str = os.getenv("OPENROUTER_PRIMARY_MODEL", "openai/gpt-4o-mini")
    openrouter_fallback_model: str = os.getenv("OPENROUTER_FALLBACK_MODEL", "google/gemini-pro-1.5")
    openrouter_translation_model: str = os.getenv("OPENROUTER_TRANSLATION_MODEL", "google/gemini-pro-1.5-mini")
    app_base_url: str = os.getenv("APP_BASE_URL", "")
    app_title: str = os.getenv("APP_TITLE", "Valecta AI Auditor")
    disable_google_login: bool = os.getenv("DISABLE_GOOGLE_LOGIN", "false").lower() == "true"
    aws_access_key_id: str = os.getenv("AWS_ACCESS_KEY_ID", "")
    aws_secret_access_key: str = os.getenv("AWS_SECRET_ACCESS_KEY", "")
    aws_session_token: str = os.getenv("AWS_SESSION_TOKEN", "")
    aws_region: str = os.getenv("AWS_REGION", "us-east-1")
    s3_bucket: str = os.getenv("S3_BUCKET", "")
    lokalise_api_token: str = os.getenv("LOKALISE_API_TOKEN", "")
    lokalise_project_id: str = os.getenv("LOKALISE_PROJECT_ID", "")
    lokalise_base_url: str = os.getenv("LOKALISE_BASE_URL", "https://api.lokalise.com/api2/projects")
    default_language: str = os.getenv("DEFAULT_LANGUAGE", "en")
    supported_languages: Tuple[str, ...] = tuple(
        lang.strip().lower() for lang in os.getenv("SUPPORTED_LANGUAGES", "en,nl,de,fr,es").split(",") if lang.strip()
    )
    clause_batch_size: int = max(1, int(os.getenv("CLAUSE_BATCH_SIZE", "10")))
    max_parallel_clause_tasks: int = max(1, int(os.getenv("MAX_PARALLEL_CLAUSE_TASKS", "4")))


SETTINGS: Final = AppSettings()

