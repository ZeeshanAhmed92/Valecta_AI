import json

import utils.translation as translation_mod
import utils.s3_utils as s3_mod


class FakeResponse:
    def __init__(self, payload):
        self.content = json.dumps(payload)


class DummyTranslator:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return FakeResponse(self.payload)


def test_translate_to_english_returns_translation(monkeypatch):
    dummy = DummyTranslator({"language": "es", "translation": "Hello world"})
    monkeypatch.setattr(
        translation_mod, "create_translator", lambda model=None: dummy, raising=False
    )

    result = translation_mod.translate_to_english("Hola mundo")

    assert result == "Hello world"
    assert dummy.calls  # ensures translator was invoked


def test_translate_to_english_falls_back_on_json_error(monkeypatch):
    class BadResponse:
        content = "not-json"

    class BadTranslator:
        def invoke(self, messages):
            return BadResponse()

    monkeypatch.setattr(
        translation_mod, "create_translator", lambda model=None: BadTranslator(), raising=False
    )

    text = "Bonjour"
    assert translation_mod.translate_to_english(text) == text


def test_translate_to_english_uses_cache_when_available(monkeypatch):
    dummy = DummyTranslator({"language": "es", "translation": "Hello world"})
    monkeypatch.setattr(
        translation_mod, "create_translator", lambda model=None: dummy, raising=False
    )
    monkeypatch.setattr(translation_mod, "s3_enabled", lambda: True, raising=False)
    monkeypatch.setattr(translation_mod, "get_cached_translation", lambda project, key: "Cached translation", raising=False)
    monkeypatch.setattr(translation_mod, "store_cached_translation", lambda project, key, text: True, raising=False)

    result = translation_mod.translate_to_english("Hola mundo", project="test-project")

    assert result == "Cached translation"
    assert not dummy.calls  # translator should not be called when cache hit


def test_translate_to_english_stores_in_cache_on_miss(monkeypatch):
    dummy = DummyTranslator({"language": "es", "translation": "Hello world"})
    monkeypatch.setattr(
        translation_mod, "create_translator", lambda model=None: dummy, raising=False
    )
    monkeypatch.setattr(translation_mod, "s3_enabled", lambda: True, raising=False)
    monkeypatch.setattr(translation_mod, "get_cached_translation", lambda project, key: None, raising=False)
    stored = []
    monkeypatch.setattr(
        translation_mod,
        "store_cached_translation",
        lambda project, key, text: stored.append((project, key, text)) or True,
        raising=False,
    )

    result = translation_mod.translate_to_english("Hola mundo", project="test-project")

    assert result == "Hello world"
    assert dummy.calls  # translator should be called
    assert stored  # should have stored in cache
    assert stored[0][0] == "test-project"
    assert stored[0][2] == "Hello world"


def test_translate_to_english_skips_cache_when_s3_disabled(monkeypatch):
    dummy = DummyTranslator({"language": "es", "translation": "Hello world"})
    monkeypatch.setattr(
        translation_mod, "create_translator", lambda model=None: dummy, raising=False
    )
    monkeypatch.setattr(translation_mod, "s3_enabled", lambda: False, raising=False)

    result = translation_mod.translate_to_english("Hola mundo", project="test-project")

    assert result == "Hello world"
    assert dummy.calls  # translator should be called even with project set


def test_translate_to_english_skips_translation_for_english_text(monkeypatch):
    """Test that English text is returned unchanged without translation."""
    english_text = "This is an English document about ISO 27001 compliance."
    dummy = DummyTranslator({"language": "en", "translation": "Some translated version"})
    monkeypatch.setattr(
        translation_mod, "create_translator", lambda model=None: dummy, raising=False
    )
    monkeypatch.setattr(translation_mod, "s3_enabled", lambda: False, raising=False)

    result = translation_mod.translate_to_english(english_text, project="test-project")

    # Should return original text, not the "translation" from LLM
    assert result == english_text
    assert dummy.calls  # LLM is still called for detection, but result is ignored

