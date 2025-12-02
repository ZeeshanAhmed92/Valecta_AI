#!/usr/bin/env python3
"""
Clear translation cache to force reload from Lokalise.

Usage:
    python scripts/clear_translation_cache.py [language_code]
    
Examples:
    python scripts/clear_translation_cache.py        # Clear all caches
    python scripts/clear_translation_cache.py nl     # Clear only Dutch cache
    python scripts/clear_translation_cache.py de     # Clear only German cache
"""

import sys
from pathlib import Path

# Add parent directory to path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from utils.i18n import clear_cache

def main():
    """Clear translation cache."""
    language = sys.argv[1] if len(sys.argv) > 1 else None
    
    if language:
        print(f"🗑️  Clearing translation cache for: {language}")
        clear_cache(language)
        print(f"✅ Cache cleared for {language}")
        print(f"   Translations will be fetched from Lokalise on next app load")
    else:
        print("🗑️  Clearing all translation caches...")
        clear_cache()
        print("✅ All caches cleared")
        print("   Translations will be fetched from Lokalise on next app load")
    
    print("\n💡 Tip: Restart your Streamlit app to see the changes")

if __name__ == "__main__":
    main()

