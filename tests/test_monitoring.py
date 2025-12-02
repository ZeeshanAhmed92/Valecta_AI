from dataclasses import replace

import utils.monitoring as monitoring


def test_init_observability_calls_sentry(monkeypatch):
    called = {}
    captured_events = []

    class FakeClient:
        @staticmethod
        def capture_message(message, level=None):
            captured_events.append((message, level))

        @staticmethod
        def capture_exception(exc):
            captured_events.append(("exception", exc))

    def fake_init(**kwargs):
        called.update(kwargs)
        return FakeClient()

    monkeypatch.setattr(
        monitoring,
        "sentry_sdk",
        type("SDK", (), {"init": staticmethod(fake_init), "capture_message": FakeClient.capture_message, "capture_exception": FakeClient.capture_exception}),
    )
    monkeypatch.setattr(
        monitoring,
        "SETTINGS",
        replace(
            monitoring.SETTINGS,
            sentry_dsn="https://example",
            sentry_traces_sample_rate=0.5,
            deployment_env="prod",
            release="1.0.0",
        ),
        raising=False,
    )

    monitoring.init_observability()

    monitoring.sentry_sdk.capture_message("Test warning", level="warning")
    monitoring.sentry_sdk.capture_message("Test error", level="error")
    monitoring.sentry_sdk.capture_exception(ValueError("boom"))

    assert called["dsn"] == "https://example"
    assert called["traces_sample_rate"] == 0.5
    assert called["environment"] == "prod"
    assert called["release"] == "1.0.0"
    assert ("Test warning", "warning") in captured_events
    assert ("Test error", "error") in captured_events
    assert captured_events[-1][0] == "exception"


def test_init_observability_skips_without_dsn(monkeypatch):
    monkeypatch.setattr(monitoring, "sentry_sdk", type("SDK", (), {"init": staticmethod(lambda **kwargs: (_ for _ in ()).throw(AssertionError("should not call")))}))
    monkeypatch.setattr(
        monitoring,
        "SETTINGS",
        replace(monitoring.SETTINGS, sentry_dsn=""),
        raising=False,
    )

    monitoring.init_observability()  # should not raise

