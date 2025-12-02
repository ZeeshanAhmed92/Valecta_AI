import pytest
from dataclasses import replace
from botocore.exceptions import BotoCoreError
from sentry_sdk import Hub
from sentry_sdk import capture_exception

import utils.s3_utils as s3_utils


@pytest.fixture(autouse=True)
def restore_client():
    """Ensure global S3 client cache resets between tests."""
    yield
    s3_utils._s3_client = None  # pylint: disable=protected-access


def test_missing_s3_bucket_disables_client(monkeypatch):
    monkeypatch.setattr(s3_utils, "SETTINGS", replace(s3_utils.SETTINGS, s3_bucket=""), raising=False)

    assert s3_utils.s3_enabled() is False


def test_build_client_requires_credentials(monkeypatch):
    monkeypatch.setattr(s3_utils, "SETTINGS", replace(s3_utils.SETTINGS, s3_bucket="dummy-bucket"), raising=False)
    monkeypatch.setattr(
        s3_utils,
        "boto3",
        type(
            "Dummy",
            (),
            {"client": staticmethod(lambda *args, **kwargs: ("client", kwargs))},
        ),
    )

    client = s3_utils._get_client()
    assert client[0] == "client"
    assert client[1]["region_name"] == s3_utils.SETTINGS.aws_region


def test_list_project_files_reports_sentry(monkeypatch):
    events = []

    class BadPaginator:
        def paginate(self, **kwargs):
            raise BotoCoreError(error_message="boom")

    class FakeClient:
        def get_paginator(self, name):
            return BadPaginator()

    monkeypatch.setattr(s3_utils, "capture_exception", lambda exc: events.append(exc), raising=False)
    monkeypatch.setattr(s3_utils, "_get_client", lambda: FakeClient(), raising=False)
    monkeypatch.setattr(
        s3_utils, "SETTINGS", replace(s3_utils.SETTINGS, s3_bucket="bucket"), raising=False
    )

    assert s3_utils.list_project_files("proj") == []
    assert events and isinstance(events[0], BotoCoreError)

