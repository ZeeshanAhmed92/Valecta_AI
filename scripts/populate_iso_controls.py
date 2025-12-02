"""
Script to populate ISO 27001:2022 Annex A controls into the database.
Reads from the JSON file and inserts into annex_controls table.
"""

import json
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.db_utils import DatabaseManager, get_all_annex_controls


def load_iso_controls_json(file_path: Path) -> list:
    """Load ISO 27001 controls from JSON file."""
    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)


def populate_controls(db: DatabaseManager, controls_data: list) -> int:
    """Insert ISO controls into the database."""
    # Check if controls already exist
    existing = get_all_annex_controls(db)
    existing_codes = {ctrl["code"] for ctrl in existing}
    
    insert_query = """
        INSERT INTO annex_controls (code, title, description, clause, domain)
        VALUES %s
        ON CONFLICT (code) DO UPDATE SET
            title = EXCLUDED.title,
            description = EXCLUDED.description,
            clause = EXCLUDED.clause,
            domain = EXCLUDED.domain,
            updated_at = CURRENT_TIMESTAMP
    """
    
    values_to_insert = []
    for control in controls_data:
        # Handle different JSON field name variations
        code = control.get("Control ID") or control.get("Control Id") or control.get("code") or control.get("control_id")
        title = control.get("Control Title") or control.get("title") or control.get("control_title")
        description = control.get("Description") or control.get("description") or ""
        clause = control.get("Clause") or control.get("clause") or ""
        domain = control.get("Section") or control.get("Domain") or control.get("domain") or ""
        
        if not code or not title:
            print(f"⚠️  Skipping control with missing code or title: {control}")
            continue
        
        # Extract clause from code (e.g., "A.5.1" -> "A.5")
        if not clause and "." in code:
            clause = ".".join(code.split(".")[:-1])
        
        # Extract domain from Section if available (e.g., "A.5 (Organisational Controls)" -> "Organisational Controls")
        if domain and "(" in domain:
            domain = domain.split("(")[1].replace(")", "").strip()
        
        values_to_insert.append((code, title, description, clause, domain))
    
    if not values_to_insert:
        print("❌ No valid controls to insert")
        return 0
    
    # Use execute_values for bulk insert
    from psycopg2.extras import execute_values
    
    conn = db.get_connection()
    try:
        with conn.cursor() as cursor:
            execute_values(cursor, insert_query, values_to_insert)
            conn.commit()
            inserted_count = cursor.rowcount
            print(f"✅ Inserted/updated {inserted_count} controls")
            return inserted_count
    except Exception as e:
        conn.rollback()
        print(f"❌ Error inserting controls: {e}")
        raise
    finally:
        db.return_connection(conn)


def main():
    """Main function."""
    # Load controls from JSON
    json_path = Path(__file__).parent.parent / "data" / "ISO_27001_2022_Controls_List.json"
    
    if not json_path.exists():
        print(f"❌ JSON file not found: {json_path}")
        print("Please ensure the ISO 27001 controls JSON file exists in the data directory.")
        sys.exit(1)
    
    print(f"📄 Loading controls from {json_path}")
    controls_data = load_iso_controls_json(json_path)
    print(f"📊 Found {len(controls_data)} controls in JSON file")
    
    # Connect to database
    print("🔌 Connecting to database...")
    db = DatabaseManager()
    
    # Populate controls
    print("💾 Inserting controls into database...")
    count = populate_controls(db, controls_data)
    
    # Verify
    existing = get_all_annex_controls(db)
    print(f"✅ Database now contains {len(existing)} controls")
    
    print("✨ Done!")


if __name__ == "__main__":
    main()

