"""
Observability helpers (currently Sentry).
"""

from __future__ import annotations

import os

import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.integrations.stdlib import StdlibIntegration

from src.config import SETTINGS


def init_observability() -> None:
    """
    Initialize Sentry if a DSN is provided.
    Explicitly specify integrations to avoid auto-detection issues.
    """
    if not SETTINGS.sentry_dsn:
        return

    # Explicitly specify integrations to avoid auto-detection issues
    # with FastAPI/Starlette integrations that may not be compatible
    integrations = [
        LoggingIntegration(level=None, event_level=None),
        StdlibIntegration(),
    ]

    sentry_sdk.init(
        dsn=SETTINGS.sentry_dsn,
        traces_sample_rate=SETTINGS.sentry_traces_sample_rate,
        environment=SETTINGS.deployment_env,
        release=SETTINGS.release,
        integrations=integrations,
        # Disable auto-detection of integrations
        default_integrations=False,
    )

