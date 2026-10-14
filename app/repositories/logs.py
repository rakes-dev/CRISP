"""Logs repository + audit writer.

Every operationally significant event is written here with its session context and,
where relevant, a confidence score — the single audit trail for the demo narrative.
"""
from __future__ import annotations

from typing import Optional

from app.database import db


def write(
    event_type: str,
    event_details: str = "",
    user_id: Optional[int] = None,
    session_id: Optional[int] = None,
    related_alert_id: Optional[int] = None,
) -> int:
    return db.execute(
        """INSERT INTO logs (user_id, event_type, event_details, session_id, related_alert_id)
           VALUES (?, ?, ?, ?, ?)""",
        (user_id, event_type, event_details, session_id, related_alert_id),
    )


def list_logs(
    event_type: Optional[str] = None,
    session_id: Optional[int] = None,
    user_id: Optional[int] = None,
    limit: int = 500,
) -> list:
    clauses, params = [], []
    if event_type:
        clauses.append("l.event_type = ?")
        params.append(event_type)
    if session_id:
        clauses.append("l.session_id = ?")
        params.append(session_id)
    if user_id:
        clauses.append("l.user_id = ?")
        params.append(user_id)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)
    return db.query_all(
        f"""SELECT l.*, u.name AS user_name, u.role AS user_role,
                   s.session_name AS session_name
            FROM logs l
            LEFT JOIN users u ON u.user_id = l.user_id
            LEFT JOIN monitoring_sessions s ON s.session_id = l.session_id
            {where}
            ORDER BY l.timestamp DESC, l.log_id DESC
            LIMIT ?""",
        params,
    )


def distinct_event_types() -> list[str]:
    rows = db.query_all("SELECT DISTINCT event_type FROM logs ORDER BY event_type")
    return [r["event_type"] for r in rows]
