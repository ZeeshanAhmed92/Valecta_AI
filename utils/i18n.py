"""
Internationalization (i18n) utilities using Lokalise API.

This module provides translation functionality by fetching translations from Lokalise
and caching them locally for performance. It supports multiple languages and provides
a simple translation function `t()` for use throughout the application.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Dict, Optional, Any
from functools import lru_cache

import requests
from sentry_sdk import capture_exception

from src.config import SETTINGS, PATHS

LOGGER = logging.getLogger(__name__)

# Cache directory for translations
CACHE_DIR = PATHS.base_dir / ".translations"
CACHE_DIR.mkdir(exist_ok=True)

# In-memory cache for translations (language -> key -> value)
_translation_cache: Dict[str, Dict[str, str]] = {}

# Cache expiration time (1 hour)
# Set to 0 to disable caching (always fetch from Lokalise)
CACHE_EXPIRY_SECONDS = int(os.getenv("LOKALISE_CACHE_EXPIRY", "3600"))


def _get_cache_file(language: str) -> Path:
    """Get the cache file path for a language."""
    return CACHE_DIR / f"{language}.json"


def _load_cached_translations(language: str) -> Optional[Dict[str, str]]:
    """Load translations from local cache file."""
    cache_file = _get_cache_file(language)
    if not cache_file.exists():
        return None
    
    try:
        with open(cache_file, "r", encoding="utf-8") as f:
            data = json.load(f)
            # Check if cache is still valid
            if time.time() - data.get("timestamp", 0) < CACHE_EXPIRY_SECONDS:
                return data.get("translations", {})
    except Exception as e:
        LOGGER.warning(f"Failed to load translation cache for {language}: {e}")
    
    return None


def _save_cached_translations(language: str, translations: Dict[str, str]) -> None:
    """Save translations to local cache file."""
    cache_file = _get_cache_file(language)
    try:
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "timestamp": time.time(),
                    "translations": translations,
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
    except Exception as e:
        LOGGER.warning(f"Failed to save translation cache for {language}: {e}")


def _fetch_translations_from_lokalise(language: str) -> Dict[str, str]:
    """
    Fetch translations from Lokalise API.
    
    Returns:
        Dictionary mapping translation keys to translated values.
    """
    if not SETTINGS.lokalise_api_token or not SETTINGS.lokalise_project_id:
        LOGGER.warning("Lokalise API token or project ID not configured. Using fallback translations.")
        return {}
    
    # Try different JSON formats in order of preference
    formats_to_try = ["json", "json_structured"]
    data = None
    
    for json_format in formats_to_try:
        try:
            # Lokalise API endpoint for downloading translations
            # Format: POST /api2/projects/{project_id}/files/download
            url = f"{SETTINGS.lokalise_base_url}/{SETTINGS.lokalise_project_id}/files/download"
            
            headers = {
                "X-Api-Token": SETTINGS.lokalise_api_token,
                "Content-Type": "application/json",
            }
            
            # Lokalise download endpoint requires POST with JSON body
            payload = {
                "format": json_format,
                "original_filenames": False,
                "replace_breaks": True,
                "filter_langs": [language],
                "export_empty_as": "skip",  # Skip empty translations
            }
            
            response = requests.post(url, headers=headers, json=payload, timeout=30)
            response.raise_for_status()
            
            data = response.json()
            
            # If we got a valid response, break out of the loop
            if "bundle_url" in data or "files" in data:
                break
                
        except requests.exceptions.RequestException as e:
            LOGGER.warning(f"Failed to fetch translations with format '{json_format}': {e}")
            if json_format == formats_to_try[-1]:  # Last format
                # Don't raise, just return empty dict to fall back to English
                LOGGER.error(f"All translation fetch attempts failed. Falling back to English defaults.")
                return {}
            continue  # Try next format
    
    # If no valid data was retrieved, return empty dict
    if data is None:
        LOGGER.warning("No translation data retrieved from Lokalise. Using English defaults.")
        return {}
    
    # Parse Lokalise response format
    try:
        # Check if we have valid data
        if data is None:
            LOGGER.warning("No data received from Lokalise. Using English defaults.")
            return {}
        
        # The response contains a "bundle_url" that we need to fetch
        if "bundle_url" in data:
            bundle_url = data["bundle_url"]
            try:
                bundle_response = requests.get(bundle_url, timeout=30)
                bundle_response.raise_for_status()
            except requests.exceptions.RequestException as e:
                LOGGER.warning(f"Failed to fetch bundle from Lokalise: {e}. Using English defaults.")
                return {}
            
            # Check content type
            content_type = bundle_response.headers.get("Content-Type", "").lower()
            
            # Handle JSON format
            if "json" in content_type or bundle_url.endswith(".json"):
                try:
                    bundle_data = bundle_response.json()
                    # Flatten the nested structure (Lokalise returns nested JSON)
                    translations = {}
                    _flatten_translations(bundle_data, translations)
                    if translations:
                        LOGGER.info(f"Successfully loaded {len(translations)} translations for {language}")
                        return translations
                except json.JSONDecodeError as e:
                    LOGGER.warning(f"Failed to parse JSON from bundle: {e}")
            
            # Handle ZIP format (Lokalise sometimes returns ZIP archives)
            elif "zip" in content_type or bundle_url.endswith(".zip"):
                try:
                    import zipfile
                    import io
                    zip_data = zipfile.ZipFile(io.BytesIO(bundle_response.content))
                    # Look for JSON files in the ZIP
                    for file_name in zip_data.namelist():
                        if file_name.endswith(".json"):
                            with zip_data.open(file_name) as json_file:
                                bundle_data = json.load(json_file)
                                translations = {}
                                _flatten_translations(bundle_data, translations)
                                if translations:
                                    LOGGER.info(f"Successfully loaded {len(translations)} translations from ZIP for {language}")
                                    return translations
                except Exception as e:
                    LOGGER.warning(f"Failed to extract translations from ZIP: {e}")
            
            # Try to parse as JSON anyway (in case content-type is wrong)
            try:
                bundle_data = bundle_response.json()
                translations = {}
                _flatten_translations(bundle_data, translations)
                if translations:
                    LOGGER.info(f"Successfully loaded {len(translations)} translations (auto-detected JSON) for {language}")
                    return translations
            except (json.JSONDecodeError, ValueError):
                pass
            
            # If all else fails, log the issue
            LOGGER.warning(
                f"Lokalise bundle format not recognized. "
                f"Content-Type: {content_type}, "
                f"URL: {bundle_url}, "
                f"Size: {len(bundle_response.content)} bytes"
            )
            return {}
        elif "files" in data:
            # Alternative response format - files array
            translations = {}
            for file_data in data.get("files", []):
                if file_data.get("lang_iso") == language:
                    # Parse the file content
                    file_url = file_data.get("url")
                    if file_url:
                        try:
                            file_response = requests.get(file_url, timeout=30)
                            file_response.raise_for_status()
                            file_content = file_response.json()
                            _flatten_translations(file_content, translations)
                        except requests.exceptions.RequestException as e:
                            LOGGER.warning(f"Failed to fetch file from Lokalise: {e}. Using English defaults.")
                            continue
            return translations
        else:
            LOGGER.warning(f"Unexpected Lokalise response format. Keys: {list(data.keys())}")
            return {}
            
    except requests.exceptions.RequestException as e:
        # Don't log to Sentry for translation fetch errors - just use English fallback
        LOGGER.warning(f"Failed to fetch translations from Lokalise: {e}. Using English defaults.")
        return {}
    except Exception as e:
        # Don't log to Sentry for translation fetch errors - just use English fallback
        LOGGER.warning(f"Error processing Lokalise translations: {e}. Using English defaults.")
        return {}
    except:
        # Catch any other unexpected errors and return empty dict for English fallback
        LOGGER.warning("Unexpected error fetching translations. Using English defaults.")
        return {}


def _flatten_translations(data: Any, result: Dict[str, str], prefix: str = "") -> None:
    """
    Flatten nested JSON structure from Lokalise into a flat key-value dictionary.
    
    Handles both structured JSON (with metadata) and flat JSON formats.
    
    Args:
        data: The nested JSON data from Lokalise
        result: Dictionary to populate with flattened translations
        prefix: Current key prefix for nested structures
    """
    if isinstance(data, dict):
        # Check if this is a structured JSON format with translation objects
        # Lokalise structured JSON: {"key": {"translation": "value", "other_meta": ...}}
        if "translation" in data and len(data) > 0:
            # This is a translation object, extract the translation value
            translation_value = data.get("translation", "")
            if prefix:
                result[prefix] = str(translation_value) if translation_value is not None else ""
            return
        
        # Regular nested dictionary
        for key, value in data.items():
            # Skip metadata keys in structured JSON
            if key in ["translation", "is_fuzzy", "is_reviewed", "reviewed_by", "words", "custom_translation_statuses"]:
                if key == "translation" and prefix:
                    result[prefix] = str(value) if value is not None else ""
                continue
            
            new_key = f"{prefix}.{key}" if prefix else key
            _flatten_translations(value, result, new_key)
    elif isinstance(data, list):
        for i, item in enumerate(data):
            new_key = f"{prefix}[{i}]" if prefix else f"[{i}]"
            _flatten_translations(item, result, new_key)
    else:
        # Leaf value - store as translation
        if prefix:
            result[prefix] = str(data) if data is not None else ""


def _get_translations(language: str) -> Dict[str, str]:
    """
    Get translations for a language, using cache if available.
    
    Args:
        language: Language code (e.g., 'en', 'nl', 'de')
    
    Returns:
        Dictionary of translation key -> translated value
    """
    # Check in-memory cache first
    if language in _translation_cache:
        return _translation_cache[language]
    
    # Try to load from file cache
    translations = _load_cached_translations(language)
    
    if translations is None:
        # Fetch from Lokalise
        translations = _fetch_translations_from_lokalise(language)
        
        # Save to cache
        if translations:
            _save_cached_translations(language, translations)
    
    # Store in memory cache
    _translation_cache[language] = translations or {}
    
    return _translation_cache[language]


def t(key: str, language: Optional[str] = None, default: Optional[str] = None, **kwargs) -> str:
    """
    Translate a key to the specified language.
    
    Args:
        key: Translation key (e.g., 'nav.dashboard', 'button.analyze')
        language: Language code (defaults to session state or 'en')
        default: Default value if translation not found (defaults to key)
        **kwargs: Format arguments for string interpolation (e.g., name='John')
    
    Returns:
        Translated string with optional formatting
    
    Example:
        t('welcome.message', name='Alice') -> "Welcome, Alice!"
    """
    if language is None:
        # Try to get from Streamlit session state
        try:
            import streamlit as st
            language = st.session_state.get("language", SETTINGS.default_language)
        except Exception:
            language = SETTINGS.default_language
    
    # Normalize language code
    language = language.lower()[:2]  # Use first 2 characters (e.g., 'en', 'nl')
    
    # Get translations
    translations = _get_translations(language)
    
    # Get translated value
    translated = translations.get(key, default or key)
    
    # Apply formatting if kwargs provided
    if kwargs:
        try:
            translated = translated.format(**kwargs)
        except (KeyError, ValueError) as e:
            LOGGER.warning(f"Failed to format translation '{key}': {e}")
    
    return translated


def set_language(language: str) -> None:
    """
    Set the current language (stores in Streamlit session state).
    
    Args:
        language: Language code (e.g., 'en', 'nl', 'de')
    """
    try:
        import streamlit as st
        st.session_state.language = language.lower()[:2]
    except Exception:
        pass


def get_language() -> str:
    """
    Get the current language from session state.
    
    Returns:
        Language code (defaults to 'en')
    """
    try:
        import streamlit as st
        return st.session_state.get("language", SETTINGS.default_language)
    except Exception:
        return SETTINGS.default_language


def clear_cache(language: Optional[str] = None) -> None:
    """
    Clear translation cache for a language or all languages.
    
    Args:
        language: Language code to clear (None = clear all)
    """
    if language:
        _translation_cache.pop(language, None)
        cache_file = _get_cache_file(language)
        if cache_file.exists():
            cache_file.unlink()
            LOGGER.info(f"Cleared translation cache for {language}")
    else:
        _translation_cache.clear()
        for cache_file in CACHE_DIR.glob("*.json"):
            cache_file.unlink()
        LOGGER.info("Cleared all translation caches")


def refresh_translations(language: Optional[str] = None) -> None:
    """
    Force refresh translations from Lokalise by clearing cache and fetching again.
    
    Args:
        language: Language code to refresh (None = refresh current language)
    """
    if language is None:
        try:
            import streamlit as st
            language = st.session_state.get("language", SETTINGS.default_language)
        except Exception:
            language = SETTINGS.default_language
    
    language = language.lower()[:2]
    
    # Clear cache for this language
    clear_cache(language)
    
    # Force fetch from Lokalise
    try:
        translations = _fetch_translations_from_lokalise(language)
        if translations:
            _save_cached_translations(language, translations)
            _translation_cache[language] = translations
            LOGGER.info(f"Refreshed {len(translations)} translations for {language}")
        else:
            LOGGER.warning(f"No translations fetched for {language}")
    except Exception as e:
        LOGGER.warning(f"Failed to refresh translations for {language}: {e}")

