"""Monitoring sessions repository [v1.2].

The operational container that gates surveillance and stamps all activity.
"""
from __future__ import annotations

from typing import Optional

from app.database import db


def create(session_name: str, location_venue: str, session_type: str, started_by: int) -> int:
    return db.execute(
        """INSERT INTO monitoring_sessions (session_name, location_venue, session_type, started_by, status)
           VALUES (?, ?, ?, ?, 'Active')""",
        (session_name, location_venue, session_type, started_by),
    )


def get(session_id: int):
    return db.query_one(
        """SELECT s.*, u.name AS started_by_name
           FROM monitoring_sessions s LEFT JOIN users u ON u.user_id = s.started_by
           WHERE s.session_id = ?""",
        (session_id,),
    )


def end(session_id: int) -> None:
    db.execute(
        "UPDATE monitoring_sessions SET status = 'Ended', ended_at = CURRENT_TIMESTAMP WHERE session_id = ?",
        (session_id,),
    )


def list_all() -> list:
    return db.query_all(
        """SELECT s.*, u.name AS started_by_name,
                  (SELECT COUNT(*) FROM alerts a WHERE a.session_id = s.session_id) AS alert_count,
                  (SELECT COUNT(*) FROM session_handled_matches h WHERE h.session_id = s.session_id) AS handled_count
           FROM monitoring_sessions s
           LEFT JOIN users u ON u.user_id = s.started_by
           ORDER BY s.started_at DESC"""
    )


def list_active() -> list:
    return db.query_all(
        """SELECT s.*, u.name AS started_by_name
           FROM monitoring_sessions s LEFT JOIN users u ON u.user_id = s.started_by
           WHERE s.status = 'Active'
           ORDER BY s.started_at DESC"""
    )


def is_active(session_id: Optional[int]) -> bool:
    if not session_id:
        return False
    row = db.query_one(
        "SELECT 1 FROM monitoring_sessions WHERE session_id = ? AND status = 'Active'",
        (session_id,),
    )
    return row is not None
