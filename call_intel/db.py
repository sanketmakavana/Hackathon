from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "call_intel.db"


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_hash TEXT NOT NULL UNIQUE,
            original_name TEXT NOT NULL,
            stored_path TEXT NOT NULL,
            duration_seconds REAL,
            transcript TEXT,
            segments_json TEXT,
            analysis_json TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            error_message TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now'))
        )
        """
    )
    conn.commit()


@dataclass
class CallRow:
    id: int
    file_hash: str
    original_name: str
    stored_path: str
    duration_seconds: float | None
    transcript: str | None
    segments_json: str | None
    analysis_json: str | None
    status: str
    error_message: str | None


def row_to_call(row: sqlite3.Row) -> CallRow:
    return CallRow(
        id=row["id"],
        file_hash=row["file_hash"],
        original_name=row["original_name"],
        stored_path=row["stored_path"],
        duration_seconds=row["duration_seconds"],
        transcript=row["transcript"],
        segments_json=row["segments_json"],
        analysis_json=row["analysis_json"],
        status=row["status"],
        error_message=row["error_message"],
    )


def insert_call(
    conn: sqlite3.Connection,
    *,
    file_hash: str,
    original_name: str,
    stored_path: str,
    duration_seconds: float | None,
    status: str = "pending",
) -> int:
    conn.execute(
        """
        INSERT INTO calls (file_hash, original_name, stored_path, duration_seconds, status, updated_at)
        VALUES (?, ?, ?, ?, ?, datetime('now'))
        """,
        (file_hash, original_name, stored_path, duration_seconds, status),
    )
    conn.commit()
    return int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])


def upsert_call_by_hash(
    conn: sqlite3.Connection,
    *,
    file_hash: str,
    original_name: str,
    stored_path: str,
    duration_seconds: float | None,
) -> int:
    cur = conn.execute("SELECT id FROM calls WHERE file_hash = ?", (file_hash,))
    row = cur.fetchone()
    if row:
        cid = int(row[0])
        conn.execute(
            """
            UPDATE calls SET
                original_name = ?,
                stored_path = ?,
                duration_seconds = ?,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (original_name, stored_path, duration_seconds, cid),
        )
        conn.commit()
        return cid
    return insert_call(
        conn,
        file_hash=file_hash,
        original_name=original_name,
        stored_path=stored_path,
        duration_seconds=duration_seconds,
    )


def update_call_fields(
    conn: sqlite3.Connection,
    call_id: int,
    *,
    transcript: str | None = None,
    segments_json: str | None = None,
    analysis_json: str | None = None,
    status: str | None = None,
    error_message: str | None = None,
) -> None:
    parts: list[str] = ["updated_at = datetime('now')"]
    vals: list[Any] = []
    if transcript is not None:
        parts.append("transcript = ?")
        vals.append(transcript)
    if segments_json is not None:
        parts.append("segments_json = ?")
        vals.append(segments_json)
    if analysis_json is not None:
        parts.append("analysis_json = ?")
        vals.append(analysis_json)
    if status is not None:
        parts.append("status = ?")
        vals.append(status)
    if error_message is not None:
        parts.append("error_message = ?")
        vals.append(error_message)
    vals.append(call_id)
    conn.execute(f"UPDATE calls SET {', '.join(parts)} WHERE id = ?", vals)
    conn.commit()


def list_calls(conn: sqlite3.Connection) -> list[CallRow]:
    cur = conn.execute(
        "SELECT * FROM calls ORDER BY datetime(updated_at) DESC, id DESC"
    )
    return [row_to_call(r) for r in cur.fetchall()]


def get_call(conn: sqlite3.Connection, call_id: int) -> CallRow | None:
    cur = conn.execute("SELECT * FROM calls WHERE id = ?", (call_id,))
    row = cur.fetchone()
    return row_to_call(row) if row else None


def delete_call(conn: sqlite3.Connection, call_id: int, *, project_root: Path) -> bool:
    """Remove DB row and delete stored audio file if it exists under project_root."""
    row = get_call(conn, call_id)
    if row is None:
        return False
    audio = project_root / row.stored_path
    try:
        if audio.is_file():
            audio.unlink()
    except OSError:
        pass
    conn.execute("DELETE FROM calls WHERE id = ?", (call_id,))
    conn.commit()
    return True


def parse_analysis(analysis_json: str | None) -> dict[str, Any] | None:
    if not analysis_json:
        return None
    try:
        return json.loads(analysis_json)
    except json.JSONDecodeError:
        return None


def list_completed_calls(conn: sqlite3.Connection) -> list[CallRow]:
    cur = conn.execute(
        "SELECT * FROM calls WHERE status = 'complete' AND analysis_json IS NOT NULL "
        "ORDER BY datetime(updated_at) DESC"
    )
    return [row_to_call(r) for r in cur.fetchall()]
