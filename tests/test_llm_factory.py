from dataclasses import replace

import utils.llm_factory as factory


def test_create_llm_uses_openrouter_settings(monkeypatch):
    captured = {}

    class DummyChat:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(factory, "ChatOpenAI", DummyChat)
    monkeypatch.setattr(
        factory,
        "SETTINGS",
        replace(
            factory.SETTINGS,
            openrouter_api_key="test-key",
            openrouter_base_url="https://openrouter.ai/api/v1",
            app_base_url="https://app",
            app_title="Valecta",
        ),
        raising=False,
    )

    factory.create_llm("openai/gpt-4o-mini")

    assert captured["model"] == "openai/gpt-4o-mini"
    assert captured["api_key"] == "test-key"
    assert captured["base_url"] == "https://openrouter.ai/api/v1"
    assert captured["default_headers"] == {
        "HTTP-Referer": "https://app",
        "X-Title": "Valecta",
    }


def test_create_llm_raises_without_api_key(monkeypatch):
    monkeypatch.setattr(
        factory,
        "SETTINGS",
        replace(factory.SETTINGS, openrouter_api_key=""),
        raising=False,
    )

    try:
        factory.create_llm("model")
    except ValueError as exc:
        assert "OPENROUTER_API_KEY" in str(exc)
    else:
        raise AssertionError("Expected ValueError when API key missing")


def test_create_translator_prefers_translation_model(monkeypatch):
    captured = {}

    def dummy_create(model_name):
        captured["model"] = model_name

    monkeypatch.setattr(factory, "create_llm", dummy_create)
    monkeypatch.setattr(
        factory,
        "SETTINGS",
        replace(
            factory.SETTINGS,
            openrouter_api_key="key",
            openrouter_translation_model="translator-model",
            openrouter_primary_model="primary-model",
        ),
        raising=False,
    )

    factory.create_translator()

    assert captured["model"] == "translator-model"

