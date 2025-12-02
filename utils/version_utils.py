"""
Version management utilities for analysis reports.
Uses semantic versioning (major.minor.patch) following GitHub standards.
"""

from __future__ import annotations

from typing import Optional, Tuple
import re


def parse_version(version_str: str) -> Tuple[int, int, int]:
    """
    Parse semantic version string into (major, minor, patch).
    
    Args:
        version_str: Version string like "0.0.0", "1.2.3", etc.
    
    Returns:
        Tuple of (major, minor, patch) integers
    
    Raises:
        ValueError: If version string is invalid
    """
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)$", version_str)
    if not match:
        raise ValueError(f"Invalid version format: {version_str}. Expected format: major.minor.patch")
    
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def format_version(major: int, minor: int, patch: int) -> str:
    """
    Format version tuple into semantic version string.
    
    Args:
        major: Major version number
        minor: Minor version number
        patch: Patch version number
    
    Returns:
        Version string like "1.2.3"
    """
    return f"{major}.{minor}.{patch}"


def get_next_version(existing_versions: list[str], version_type: str = "patch") -> str:
    """
    Get the next version based on existing versions and version type.
    
    Args:
        existing_versions: List of existing version strings (e.g., ["0.0.0", "0.0.1"])
        version_type: Type of version bump - "major", "minor", or "patch" (default)
    
    Returns:
        Next version string
    
    Examples:
        get_next_version([], "patch") -> "0.0.0"  # First version
        get_next_version(["0.0.0"], "patch") -> "0.0.1"
        get_next_version(["0.0.5"], "minor") -> "0.1.0"
        get_next_version(["0.5.2"], "major") -> "1.0.0"
    """
    if not existing_versions:
        return "0.0.0"
    
    # Parse all versions and find the highest
    parsed_versions = []
    for v in existing_versions:
        try:
            parsed_versions.append(parse_version(v))
        except ValueError:
            continue
    
    if not parsed_versions:
        return "0.0.0"
    
    # Get the highest version
    latest = max(parsed_versions)
    major, minor, patch = latest
    
    # Bump according to version type
    if version_type == "major":
        return format_version(major + 1, 0, 0)
    elif version_type == "minor":
        return format_version(major, minor + 1, 0)
    else:  # patch (default)
        return format_version(major, minor, patch + 1)


def compare_versions(version1: str, version2: str) -> int:
    """
    Compare two semantic versions.
    
    Args:
        version1: First version string
        version2: Second version string
    
    Returns:
        -1 if version1 < version2
         0 if version1 == version2
         1 if version1 > version2
    """
    v1 = parse_version(version1)
    v2 = parse_version(version2)
    
    if v1 < v2:
        return -1
    elif v1 > v2:
        return 1
    else:
        return 0

