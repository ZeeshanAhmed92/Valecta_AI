"""
Utility helpers for persisting and manipulating company metadata.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

from src.config import PATHS

CompanyMap = Dict[str, List[str]]


def _ensure_parent_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def load_companies() -> CompanyMap:
    """Load the company → contributors mapping from disk."""
    companies_file = PATHS.companies_file
    if companies_file.exists():
        with companies_file.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_companies(companies: CompanyMap) -> None:
    """Serialize the current company mapping to disk."""
    companies_file = PATHS.companies_file
    _ensure_parent_dir(companies_file)
    with companies_file.open("w", encoding="utf-8") as f:
        json.dump(companies, f, indent=2)


def delete_company(companies: CompanyMap, company_name: str) -> None:
    """Remove the specified company (and its contributors) if it exists."""
    if company_name in companies:
        del companies[company_name]
        save_companies(companies)


def delete_contributor(companies: CompanyMap, company_name: str, contributor_name: str) -> None:
    """Remove a contributor from a company if both exist."""
    if company_name in companies and contributor_name in companies[company_name]:
        companies[company_name].remove(contributor_name)
        save_companies(companies)
