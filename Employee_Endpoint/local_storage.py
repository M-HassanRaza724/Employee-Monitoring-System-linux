"""Local offline database persistence queue for the Employee Endpoint.

Exposes abstract, thread-safe primitives for managing the offline telemetry log queue
using SQLite with Write-Ahead Logging (WAL) enabled.
"""

from __future__ import annotations
import os
import json
import sqlite3
import threading
import time
import logging

logger = logging.getLogger(__name__)

DB_DIR = r"C:\ProgramData\EnterpriseMonitorAgent"
DB_PATH = os.path.join(DB_DIR, "telemetry_queue.db")

# Thread lock for full database thread safety
_db_lock = threading.Lock()


def initialize_local_db() -> None:
    """Configures the SQLite database file with WAL mode enabled.
    
    Creates the data directory if it does not exist, opens the database file,
    activates Write-Ahead Logging for concurrency, and builds the telemetry
    queue table if it's missing.
    """
    with _db_lock:
        try:
            if not os.path.exists(DB_DIR):
                os.makedirs(DB_DIR, exist_ok=True)
                logger.info("[Storage] Created data storage directory: %s", DB_DIR)

            conn = sqlite3.connect(DB_PATH)
            try:
                # Enable WAL mode for efficient concurrent read/writes
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telemetry_queue (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        event_type TEXT NOT NULL,
                        event_data TEXT NOT NULL,
                        timestamp REAL NOT NULL
                    );
                """)
                conn.commit()
                logger.info("[Storage] Offline database initialized successfully with WAL mode.")
            finally:
                conn.close()
        except Exception as exc:
            logger.error("[Storage] Failed to initialize offline database: %s", exc)


def enqueue_telemetry_log(log_item) -> None:
    """Serializes and inserts a log object into the offline table.
    
    Args:
        log_item: Can be a TelemetryLog object or a dictionary containing
                  event_type, payload (dict), and timestamp.
    """
    if hasattr(log_item, "to_dict"):
        # If it's a TelemetryLog dataclass instance
        event_type = log_item.event_type
        event_data = json.dumps(log_item.payload)
        timestamp = log_item.timestamp
    elif isinstance(log_item, dict):
        event_type = log_item.get("event_type", "Unknown")
        payload = log_item.get("payload", {})
        event_data = json.dumps(payload) if isinstance(payload, dict) else str(payload)
        timestamp = log_item.get("timestamp", time.time())
    else:
        # Fallback attribute access
        event_type = str(getattr(log_item, "event_type", "Unknown"))
        payload = getattr(log_item, "payload", {})
        event_data = json.dumps(payload) if isinstance(payload, dict) else str(payload)
        timestamp = float(getattr(log_item, "timestamp", time.time()))

    with _db_lock:
        try:
            conn = sqlite3.connect(DB_PATH)
            try:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute(
                    "INSERT INTO telemetry_queue (event_type, event_data, timestamp) VALUES (?, ?, ?);",
                    (event_type, event_data, timestamp)
                )
                conn.commit()
            finally:
                conn.close()
        except Exception as exc:
            logger.error("[Storage] Failed to enqueue telemetry log to offline DB: %s", exc)


def fetch_pending_logs(batch_size: int = 50) -> list[dict]:
    """Extracts records to prepare for transmission.
    
    Args:
        batch_size: Maximum number of records to retrieve.
        
    Returns:
        list[dict]: A list of dictionaries representing the pending telemetry entries.
    """
    with _db_lock:
        try:
            conn = sqlite3.connect(DB_PATH)
            try:
                conn.execute("PRAGMA journal_mode=WAL;")
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id, event_type, event_data, timestamp FROM telemetry_queue ORDER BY id ASC LIMIT ?;",
                    (batch_size,)
                )
                rows = cursor.fetchall()
                logs = []
                for row in rows:
                    logs.append({
                        "id": row[0],
                        "event_type": row[1],
                        "event_data": row[2],
                        "timestamp": row[3]
                    })
                return logs
            finally:
                conn.close()
        except Exception as exc:
            logger.error("[Storage] Failed to fetch pending telemetry logs: %s", exc)
            return []


def purge_transmitted_logs(log_ids: list[int]) -> None:
    """Safely removes logs from disk following verified server delivery.
    
    Args:
        log_ids: List of database row IDs to delete.
    """
    if not log_ids:
        return

    with _db_lock:
        try:
            conn = sqlite3.connect(DB_PATH)
            try:
                conn.execute("PRAGMA journal_mode=WAL;")
                placeholders = ",".join("?" for _ in log_ids)
                conn.execute(
                    f"DELETE FROM telemetry_queue WHERE id IN ({placeholders});",
                    tuple(log_ids)
                )
                conn.commit()
                logger.info("[Storage] Safely purged %d transmitted logs from database.", len(log_ids))
            finally:
                conn.close()
        except Exception as exc:
            logger.error("[Storage] Failed to purge transmitted logs from DB: %s", exc)
