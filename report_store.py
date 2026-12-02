import os
import time
import sqlite3
import json
from typing import Optional

# SEA_DATA_DIR overrides the location (the tests use a temporary folder)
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


init_db()


def cleanup_data_store(safe_hours: int = 1):
    """Removes .parquet files older than safe_hours, including ones no report points to."""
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
    """Saves the report, then deletes expired reports and their data files."""
    report_id = report["report_id"]
    report_json = json.dumps(report)
    
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO reports (report_id, data) VALUES (?, ?)",
            (report_id, report_json)
        )
        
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
        
        if to_delete:
            placeholders = ",".join("?" for _ in to_delete)
            conn.execute(f"DELETE FROM reports WHERE report_id IN ({placeholders})", to_delete)
            
            for rid in to_delete:
                parquet_path = os.path.join(DATA_STORE_DIR, f"{rid}.parquet")
                if os.path.exists(parquet_path):
                    try:
                        os.remove(parquet_path)
                    except OSError:
                        pass

    cleanup_data_store(safe_hours=safe_hours)
        
    return report_id


def get_report(report_id: str) -> Optional[dict]:
    """Fetches a report by its ID and parses it back into a Python dictionary."""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.execute("SELECT data FROM reports WHERE report_id = ?", (report_id,))
        row = cursor.fetchone()
        
    return json.loads(row[0]) if row else None