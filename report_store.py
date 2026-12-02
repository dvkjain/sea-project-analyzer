import os
import time
import sqlite3
import json
from typing import Optional

# Stored next to this file; set SEA_DATA_DIR to use another folder (the tests use a temp one)
DATA_DIR = os.environ.get("SEA_DATA_DIR", os.path.dirname(os.path.abspath(__file__)))
DB_NAME = os.path.join(DATA_DIR, "reports.db")
DATA_STORE_DIR = os.path.join(DATA_DIR, "data_store")
os.makedirs(DATA_STORE_DIR, exist_ok=True)


def dataset_path(report_id: str) -> str:
    """Where the uploaded data of a report is kept, for recalculating it after a type change."""
    return os.path.join(DATA_STORE_DIR, f"{report_id}.parquet")


def init_db():
    """Initializes the SQLite database and creates the reports table if it doesn't exist."""
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                report_id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


# Initialize the database upon module import
init_db()


def cleanup_data_store(safe_hours: int = 1):
    """
    Scans the data_store directory and removes any .parquet files 
    that are older than safe_hours based on physical file modification time.
    """
    if not os.path.exists(DATA_STORE_DIR):
        return

    now = time.time()
    max_age_seconds = safe_hours * 3600

    for filename in os.listdir(DATA_STORE_DIR):
        if filename.endswith(".parquet"):
            file_path = os.path.join(DATA_STORE_DIR, filename)
            try:
                file_age = now - os.path.getmtime(file_path)
                if file_age > max_age_seconds:
                    os.remove(file_path)
            except OSError:
                pass


def save_report(report: dict, max_records: int = 1000, safe_hours: int = 1) -> str:
    """
    Saves the report to the database and performs a hybrid cleanup 
    for both SQLite database records and physical parquet files in data_store.
    """
    report_id = report["report_id"]
    report_json = json.dumps(report)
    
    with sqlite3.connect(DB_NAME) as conn:
        # Insert or replace the new report record
        conn.execute(
            "INSERT OR REPLACE INTO reports (report_id, data) VALUES (?, ?)",
            (report_id, report_json)
        )
        
        # Find IDs of reports older than safe_hours OR exceeding max_records
        cursor = conn.execute(
            f"""
            SELECT report_id FROM reports 
            WHERE created_at <= datetime('now', '-{safe_hours} hour')
               OR report_id NOT IN (
                   SELECT report_id FROM reports 
                   ORDER BY created_at DESC 
                   LIMIT {max_records}
               )
            """
        )
        to_delete = [row[0] for row in cursor.fetchall()]
        
        # Delete matching records from the database
        if to_delete:
            placeholders = ",".join("?" for _ in to_delete)
            conn.execute(f"DELETE FROM reports WHERE report_id IN ({placeholders})", to_delete)
            
            # Delete corresponding .parquet files from disk
            for rid in to_delete:
                parquet_path = os.path.join(DATA_STORE_DIR, f"{rid}.parquet")
                if os.path.exists(parquet_path):
                    try:
                        os.remove(parquet_path)
                    except OSError:
                        pass

    # Run physical file cleanup for any orphaned files in data_store
    cleanup_data_store(safe_hours=safe_hours)
        
    return report_id


def get_report(report_id: str) -> Optional[dict]:
    """Fetches a report by its ID and parses it back into a Python dictionary."""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.execute("SELECT data FROM reports WHERE report_id = ?", (report_id,))
        row = cursor.fetchone()
        
    return json.loads(row[0]) if row else None