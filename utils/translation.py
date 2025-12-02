"""
Language detection and translation helper using OpenRouter LLMs.
"""

from __future__ import annotations

import hashlib
import json
from typing import Optional

from utils.llm_factory import create_translator
from utils.s3_utils import get_cached_translation, store_cached_translation, s3_enabled


def _compute_text_hash(text: str) -> str:
    """Compute SHA-256 hash of text for cache key."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def translate_to_english(text: str, project: Optional[str] = None) -> str:
    """
    Detect the language of the provided text and translate it to English if needed.
    Skips translation if the text is already in English.
    Uses S3 cache if project is provided and S3 is enabled.
    Returns the translated (or original) text.
    """
    if not text.strip():
        return text

    # Check cache if project and S3 are available
    cache_key = None
    if project and s3_enabled():
        cache_key = _compute_text_hash(text)
        cached = get_cached_translation(project, cache_key)
        if cached is not None:
            return cached

    # Detect language and translate only if not English
    prompt = (
        "You are a language detection and translation assistant. "
        "Analyze the user input and return JSON with: "
        "`language` (ISO 639-1 code, e.g., 'en', 'nl', 'es', 'de') and "
        "`translation` (English translation of the input, or the original text if already English). "
        "IMPORTANT: If the detected language is 'en' (English), return the original text unchanged in `translation`. "
        "Only translate if the language is NOT English."
    )
    translator = create_translator()
    response = translator.invoke(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": text[:5000]},  # limit tokens
        ]
    )
    try:
        payload = json.loads(response.content)
        detected_language = payload.get("language", "").lower()
        translated = payload.get("translation", text)
        
        # If already English, use original text (don't trust LLM translation of English text)
        if detected_language in ("en", "english"):
            translated = text
    except (ValueError, AttributeError, KeyError):
        # On error, assume English and return original
        translated = text

    # Store in cache if project and S3 are available
    if cache_key and project and s3_enabled():
        store_cached_translation(project, cache_key, translated)

    return translated

