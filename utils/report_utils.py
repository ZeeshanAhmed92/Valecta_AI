"""
Helpers for normalizing LLM JSON responses into python-native structures.
"""

from __future__ import annotations

import json
import re
from typing import Any, List


def load_json_report(results: Any) -> List[dict]:
    """
    Normalize raw LLM output into a list of dictionaries.

    The LLM often wraps JSON in code fences or returns multiple adjacent arrays.
    This helper strips wrappers, extracts the JSON arrays with regex, and merges
    them into a single python list.
    """
    if isinstance(results, list):
        if len(results) == 1 and isinstance(results[0], str):
            raw_text = results[0]
        elif all(isinstance(item, dict) for item in results):
            return results
        else:
            raw_text = "".join(results)
    elif isinstance(results, str):
        raw_text = results
    else:
        raw_text = str(results)

    raw_text = raw_text.strip()
    if raw_text.startswith("```json"):
        raw_text = raw_text.removeprefix("```json").strip()
    if raw_text.endswith("```"):
        raw_text = raw_text.removesuffix("```").strip()

    try:
        arrays = re.findall(r"\[\s*{.*?}\s*\]", raw_text, re.DOTALL)
        combined = []
        for arr in arrays:
            data = json.loads(arr)
            if isinstance(data, list):
                combined.extend(data)
            else:
                combined.append(data)
        return combined

    except json.JSONDecodeError as exc:
        print("❌ JSON parsing failed:", exc)
        print("--- JSON Preview ---")
        print(raw_text[:500])
        raise
