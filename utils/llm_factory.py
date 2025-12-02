"""
Factory helpers for creating ChatOpenAI clients configured for OpenRouter.
"""

from __future__ import annotations

from typing import Optional

from langchain_openai import ChatOpenAI

from src.config import SETTINGS


def _build_headers() -> Optional[dict]:
    headers = {}
    if SETTINGS.app_base_url:
        headers["HTTP-Referer"] = SETTINGS.app_base_url
    if SETTINGS.app_title:
        headers["X-Title"] = SETTINGS.app_title
    return headers or None


def _require_api_key() -> str:
    if not SETTINGS.openrouter_api_key:
        raise ValueError("OPENROUTER_API_KEY is not configured.")
    return SETTINGS.openrouter_api_key


def create_llm(model_name: str) -> ChatOpenAI:
    """
    Create a ChatOpenAI client pointing at OpenRouter for the specified model.
    """
    api_key = _require_api_key()
    return ChatOpenAI(
        model=model_name,
        temperature=0,
        streaming=False,
        api_key=api_key,
        base_url=SETTINGS.openrouter_base_url,
        default_headers=_build_headers(),
    )


def create_translator(model_name: Optional[str] = None) -> ChatOpenAI:
    """
    Create a translator client using the translation model or the primary model.
    """
    target_model = (
        model_name
        or SETTINGS.openrouter_translation_model
        or SETTINGS.openrouter_primary_model
    )
    return create_llm(target_model)

