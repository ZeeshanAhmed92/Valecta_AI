#!/usr/bin/env python3
"""
Upload translation keys to Lokalise via API.

This script extracts translation keys from the codebase and uploads them to Lokalise.
It can be run multiple times to update or add new keys.

Usage:
    python scripts/upload_translations_to_lokalise.py
"""

import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import requests
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Lokalise API configuration
LOKALISE_API_TOKEN = os.getenv("LOKALISE_API_TOKEN", "")
LOKALISE_PROJECT_ID = os.getenv("LOKALISE_PROJECT_ID", "")
LOKALISE_BASE_URL = os.getenv("LOKALISE_BASE_URL", "https://api.lokalise.com/api2/projects")

# Base directory (project root)
BASE_DIR = Path(__file__).resolve().parent.parent


def extract_translation_keys() -> Dict[str, str]:
    """
    Extract all translation keys and their default values from the codebase.
    
    Looks for patterns like: t("key.name", default="Default text")
    
    Returns:
        Dictionary mapping translation keys to their default English values
    """
    translations: Dict[str, str] = {}
    
    # Files to search for translation keys
    files_to_search = [
        BASE_DIR / "app.py",
        BASE_DIR / "utils" / "i18n.py",
    ]
    
    # Pattern to match t() function calls
    # Matches: t("key", default="value") or t('key', default='value')
    pattern = r't\(["\']([^"\']+)["\']\s*,\s*default\s*=\s*["\']([^"\']+)["\']'
    
    for file_path in files_to_search:
        if not file_path.exists():
            continue
            
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
            
        # Find all matches
        matches = re.finditer(pattern, content)
        for match in matches:
            key = match.group(1)
            default_value = match.group(2)
            translations[key] = default_value
    
    return translations


def create_json_file(translations: Dict[str, str], output_file: Path) -> None:
    """
    Create a JSON file with translations in Lokalise format.
    
    Args:
        translations: Dictionary of key -> value translations
        output_file: Path to output JSON file
    """
    # Create nested structure for Lokalise (flat keys)
    # Lokalise expects a simple key-value structure
    data = {}
    for key, value in translations.items():
        data[key] = value
    
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    
    print(f"✅ Created translation file: {output_file}")
    print(f"   Contains {len(translations)} translation keys")


def upload_to_lokalise(json_file: Path, language_code: str = "en") -> bool:
    """
    Upload translation keys to Lokalise via API.
    
    Uses the keys/import endpoint which is more reliable for adding/updating keys.
    
    Args:
        json_file: Path to JSON file with translations
        language_code: Language code (default: "en" for English)
    
    Returns:
        True if upload successful, False otherwise
    """
    if not LOKALISE_API_TOKEN or not LOKALISE_PROJECT_ID:
        print("❌ Error: LOKALISE_API_TOKEN and LOKALISE_PROJECT_ID must be set in .env file")
        return False
    
    # Read the JSON file
    with open(json_file, "r", encoding="utf-8") as f:
        translations_data = json.load(f)
    
    print(f"\n📤 Uploading {len(translations_data)} keys to Lokalise...")
    print(f"   Project ID: {LOKALISE_PROJECT_ID}")
    print(f"   Language: {language_code}")
    
    # Use keys endpoint to create/update keys with translations
    # Process in batches to avoid rate limits
    url = f"{LOKALISE_BASE_URL}/{LOKALISE_PROJECT_ID}/keys"
    
    headers = {
        "X-Api-Token": LOKALISE_API_TOKEN,
        "Content-Type": "application/json",
    }
    
    # Convert to Lokalise format: keys with translations
    keys_data = []
    for key_name, translation_value in translations_data.items():
        keys_data.append({
            "key_name": key_name,
            "platforms": ["web"],  # Required: specify platform for each key
            "translations": [
                {
                    "language_iso": language_code,
                    "translation": translation_value
                }
            ]
        })
    
    # Process in batches of 50 keys (Lokalise API limit)
    batch_size = 50
    total_keys = len(keys_data)
    inserted_count = 0
    updated_count = 0
    
    print(f"   Processing {total_keys} keys in batches of {batch_size}...")
    
    for i in range(0, total_keys, batch_size):
        batch = keys_data[i:i + batch_size]
        batch_num = (i // batch_size) + 1
        total_batches = (total_keys + batch_size - 1) // batch_size
        
        print(f"   Uploading batch {batch_num}/{total_batches} ({len(batch)} keys)...")
        
        payload = {
            "keys": batch,
            "use_automations": False,  # Don't trigger automations
        }
        
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=60)
            response.raise_for_status()
            
            result = response.json()
            
            # Count inserted/updated keys
            if "keys" in result:
                inserted_count += len([k for k in result["keys"] if k.get("inserted")])
                updated_count += len([k for k in result["keys"] if not k.get("inserted")])
            elif "inserted" in result:
                inserted_count += result.get("inserted", {}).get("keys", 0)
            elif "updated" in result:
                updated_count += result.get("updated", {}).get("keys", 0)
                
        except requests.exceptions.RequestException as e:
            print(f"   ❌ Error uploading batch {batch_num}: {e}")
            if hasattr(e, "response") and e.response is not None:
                try:
                    error_data = e.response.json()
                    print(f"      Error details: {json.dumps(error_data, indent=2)}")
                except:
                    print(f"      Response: {e.response.text}")
            # Continue with next batch
            continue
    
    if inserted_count > 0 or updated_count > 0:
        print(f"\n✅ Successfully uploaded to Lokalise!")
        if inserted_count > 0:
            print(f"   Inserted {inserted_count} new key(s)")
        if updated_count > 0:
            print(f"   Updated {updated_count} existing key(s)")
        return True
    else:
        print(f"\n⚠️  No keys were inserted or updated. Trying file upload method...")
        return _upload_via_file(json_file, language_code)


def _upload_via_file(json_file: Path, language_code: str) -> bool:
    """Fallback method: Upload via file upload endpoint."""
    url = f"{LOKALISE_BASE_URL}/{LOKALISE_PROJECT_ID}/files/upload"
    
    headers = {
        "X-Api-Token": LOKALISE_API_TOKEN,
    }
    
    # Read file content
    with open(json_file, "rb") as f:
        file_content = f.read()
    
    # Prepare multipart form data
    # Lokalise expects the file field to be named "file" and data as form fields
    files = {
        "file": (json_file.name, file_content, "application/json"),
    }
    
    # Form data parameters (as strings, not integers)
    data = {
        "lang_iso": language_code,
        "convert_placeholders": "1",
        "replace_modified": "1",
        "fill_empty": "1",
        "format": "json",
        "detect_icu_plurals": "0",
    }
    
    try:
        response = requests.post(url, headers=headers, files=files, data=data, timeout=60)
        response.raise_for_status()
        
        result = response.json()
        
        if "files" in result or "process" in result or "project_id" in result:
            print(f"✅ Successfully uploaded via file method!")
            if "files" in result:
                print(f"   Processed {len(result.get('files', []))} file(s)")
            return True
        else:
            print(f"⚠️  Warning: Unexpected response format: {result}")
            print(f"   Full response: {json.dumps(result, indent=2)}")
            # Sometimes Lokalise returns success even if format is unexpected
            if response.status_code == 200:
                print("   (Status 200, considering as success)")
                return True
            return False
                
    except requests.exceptions.RequestException as e:
        print(f"❌ Error with file upload method: {e}")
        if hasattr(e, "response") and e.response is not None:
            try:
                error_data = e.response.json()
                print(f"   Error details: {json.dumps(error_data, indent=2)}")
            except:
                print(f"   Response text: {e.response.text}")
                print(f"   Response status: {e.response.status_code}")
        return False


def main():
    """Main function to extract and upload translations."""
    print("🔍 Extracting translation keys from codebase...")
    
    # Extract keys
    translations = extract_translation_keys()
    
    if not translations:
        print("❌ No translation keys found in codebase!")
        print("   Make sure you're using t('key', default='value') format in your code")
        sys.exit(1)
    
    print(f"✅ Found {len(translations)} translation keys")
    
    # Create output directory
    output_dir = BASE_DIR / "data" / "translations"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Create JSON file
    json_file = output_dir / "translations_en.json"
    create_json_file(translations, json_file)
    
    # Upload to Lokalise
    print("\n" + "=" * 60)
    success = upload_to_lokalise(json_file, language_code="en")
    
    if success:
        print("\n✅ Translation upload completed successfully!")
        print(f"   You can now translate these keys in Lokalise for other languages")
        print(f"   JSON file saved at: {json_file}")
    else:
        print("\n❌ Translation upload failed!")
        print("   Check your Lokalise API token and project ID")
        print(f"   JSON file saved at: {json_file} (you can upload manually)")
        sys.exit(1)


if __name__ == "__main__":
    main()

