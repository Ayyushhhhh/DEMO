"""
Build a local SQLite database from the production SQL dump.
Extracts only the landslide-related tables with a limited number of rows for demo purposes.

Usage: python build_db.py [--max-rows 200] [--dump-path dummy_data/predictions.db.sql]
"""
import os
import re
import sys
import sqlite3
import argparse

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DUMP = os.path.join(SCRIPT_DIR, "dummy_data", "predictions.db.sql")
DEFAULT_SMALL_DUMP = os.path.join(SCRIPT_DIR, "data", "seed.sql")
DEFAULT_OUTPUT = os.path.join(SCRIPT_DIR, "data", "landslide.db")

# Only extract these tables (the landslide prediction pipeline tables)
TARGET_TABLES = {
    "prediction", "geo_states", "geo_districts", "geo_tehsils", "location_points"
}

# Limit rows for all tables to keep DB small for git/Render
TABLE_ROW_LIMITS = {
    "prediction": 200,
    "geo_states": 50,       # All states (~36)
    "geo_districts": 100,   # Enough for demo
    "geo_tehsils": 200,     # Enough for demo
    "location_points": 100, # Enough for demo
}


def build_database(dump_path: str, output_path: str, max_prediction_rows: int = 200):
    """Parse the SQL dump and build a clean SQLite database."""
    
    if not os.path.exists(dump_path):
        print(f"ERROR: SQL dump not found at {dump_path}")
        print("Place the predictions.db.sql file in the dummy_data/ directory.")
        sys.exit(1)

    # Ensure output directory exists
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    # Remove existing DB
    if os.path.exists(output_path):
        os.remove(output_path)

    TABLE_ROW_LIMITS["prediction"] = max_prediction_rows

    print(f"Reading SQL dump: {dump_path}")
    print(f"Target tables: {', '.join(sorted(TARGET_TABLES))}")
    print(f"Row limits: {TABLE_ROW_LIMITS}")

    conn = sqlite3.connect(output_path)
    cursor = conn.cursor()

    # Read the dump file and extract relevant statements
    with open(dump_path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()

    # Split into statements
    statements = content.split(";")
    
    create_count = 0
    insert_counts = {}

    for stmt in statements:
        stmt = stmt.strip()
        if not stmt:
            continue

        # Handle CREATE TABLE statements
        create_match = re.match(
            r'CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+"?(\w+)"?', 
            stmt, re.IGNORECASE
        )
        if create_match:
            table_name = create_match.group(1)
            if table_name in TARGET_TABLES:
                try:
                    cursor.execute(stmt + ";")
                    create_count += 1
                    print(f"  [OK] Created table: {table_name}")
                except sqlite3.OperationalError as e:
                    print(f"  [ERR] Error creating {table_name}: {e}")
            continue

        # Handle INSERT statements
        insert_match = re.match(
            r'INSERT\s+INTO\s+"?(\w+)"?', 
            stmt, re.IGNORECASE
        )
        if insert_match:
            table_name = insert_match.group(1)
            if table_name in TARGET_TABLES:
                # Apply row limit
                limit = TABLE_ROW_LIMITS.get(table_name, 9999)
                count = insert_counts.get(table_name, 0)
                if count >= limit:
                    continue
                
                try:
                    cursor.execute(stmt + ";")
                    insert_counts[table_name] = count + 1
                except sqlite3.Error:
                    pass
            continue

        # Handle BEGIN/COMMIT
        if stmt.upper() in ("BEGIN TRANSACTION", "COMMIT"):
            continue

    conn.commit()

    # Print stats
    print(f"\n{'='*50}")
    print(f"Database built: {output_path}")
    print(f"Tables created: {create_count}")
    print(f"\nRow counts:")
    for table in sorted(TARGET_TABLES):
        try:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            count = cursor.fetchone()[0]
            print(f"  {table}: {count} rows")
        except Exception:
            print(f"  {table}: (not created)")

    # Show DB file size
    conn.close()
    size_kb = os.path.getsize(output_path) / 1024
    size_mb = size_kb / 1024
    print(f"\nDatabase size: {size_kb:.1f} KB ({size_mb:.2f} MB)")
    print("Done!")


def build_from_seed(seed_path: str, output_path: str):
    """Build database from the small seed SQL file (for Render deployment)."""
    if not os.path.exists(seed_path):
        print(f"ERROR: Seed file not found at {seed_path}")
        return False
    
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    if os.path.exists(output_path):
        os.remove(output_path)

    print(f"Building from seed: {seed_path}")
    conn = sqlite3.connect(output_path)
    with open(seed_path, "r", encoding="utf-8", errors="replace") as f:
        conn.executescript(f.read())
    conn.commit()

    # Print stats
    cursor = conn.cursor()
    for table in sorted(TARGET_TABLES):
        try:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            count = cursor.fetchone()[0]
            print(f"  {table}: {count} rows")
        except Exception:
            pass
    
    conn.close()
    size_kb = os.path.getsize(output_path) / 1024
    print(f"Database size: {size_kb:.1f} KB")
    print("Done!")
    return True


def export_seed(db_path: str, seed_path: str):
    """Export the current DB as a small SQL seed file for git."""
    if not os.path.exists(db_path):
        print(f"ERROR: Database not found at {db_path}")
        return
    
    print(f"Exporting seed from: {db_path}")
    conn = sqlite3.connect(db_path)
    
    with open(seed_path, "w", encoding="utf-8") as f:
        for line in conn.iterdump():
            f.write(line + "\n")
    
    conn.close()
    size_kb = os.path.getsize(seed_path) / 1024
    print(f"Seed file: {seed_path} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build local SQLite database from SQL dump")
    parser.add_argument("--max-rows", type=int, default=200, help="Max prediction rows (default: 200)")
    parser.add_argument("--dump-path", type=str, default=DEFAULT_DUMP, help="Path to SQL dump file")
    parser.add_argument("--output", type=str, default=DEFAULT_OUTPUT, help="Output database path")
    parser.add_argument("--export-seed", action="store_true", help="Export current DB as seed SQL")
    args = parser.parse_args()

    if args.export_seed:
        export_seed(args.output, DEFAULT_SMALL_DUMP)
    else:
        # Try seed file first (for Render deployment where dummy_data/ doesn't exist)
        if not os.path.exists(args.dump_path) and os.path.exists(DEFAULT_SMALL_DUMP):
            build_from_seed(DEFAULT_SMALL_DUMP, args.output)
        else:
            build_database(args.dump_path, args.output, args.max_rows)
