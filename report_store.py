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
REPORT_TTL_HOURS = 1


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


def cleanup_data_store(safe_hours: int = REPORT_TTL_HOURS):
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


def _delete_reports(conn: sqlite3.Connection, report_ids: list):
    """Deletes these reports and their data files."""
    if not report_ids:
        return
    placeholders = ",".join("?" for _ in report_ids)
    conn.execute(f"DELETE FROM reports WHERE report_id IN ({placeholders})", report_ids)
    for rid in report_ids:
        try:
            os.remove(dataset_path(rid))
        except OSError:
            pass


def save_report(report: dict, max_records: int = 1000, safe_hours: int = REPORT_TTL_HOURS) -> str:
    """Saves the report, then deletes expired reports and their data files."""
    report_id = report["report_id"]
    report_json = json.dumps(report)

    with sqlite3.connect(DB_NAME) as conn:
        # On a re-save (a type change) only the data changes: created_at is kept, so the
        # report still expires an hour after the upload, together with its data file
        conn.execute(
            "INSERT INTO reports (report_id, data) VALUES (?, ?) "
            "ON CONFLICT(report_id) DO UPDATE SET data = excluded.data",
            (report_id, report_json)
        )

        cursor = conn.execute(
            """
            SELECT report_id FROM reports
            WHERE created_at <= datetime('now', ?)
               OR report_id NOT IN (
                   SELECT report_id FROM reports
                   ORDER BY created_at DESC
                   LIMIT ?
               )
            """,
            (f"-{safe_hours} hours", max_records),
        )
        _delete_reports(conn, [row[0] for row in cursor.fetchall()])

    cleanup_data_store(safe_hours=safe_hours)

    return report_id


def get_report(report_id: str) -> Optional[dict]:
    """The report, or None if it doesn't exist or is older than REPORT_TTL_HOURS (then it's deleted)."""
    with sqlite3.connect(DB_NAME) as conn:
        row = conn.execute(
            "SELECT data, created_at > datetime('now', ?) FROM reports WHERE report_id = ?",
            (f"-{REPORT_TTL_HOURS} hours", report_id),
        ).fetchone()
        if row and not row[1]:
            # Expired: cleanup otherwise only runs on the next upload, which may never come
            _delete_reports(conn, [report_id])
            return None

    return json.loads(row[0]) if row else None