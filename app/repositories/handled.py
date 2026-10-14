"""Handled-suppression repository [v1.2].

The authoritative suppression mechanism for Watchlist Identification. Keyed on
(session_id, watchlist_record_id): a row means "suppress further watchlist alerts
for this individual in this session". Because it is session-scoped, suppression
lapses automatically in any future session, and the watchlist record is never
modified.
"""
from __future__ import annotations

from typing import Optional

from app.database import db


def is_handled(session_id: int, watchlist_record_id: int) -> bool:
    row = db.query_one(
        "SELECT 1 FROM session_handled_matches WHERE session_id = ? AND watchlist_record_id = ?",
        (session_id, watchlist_record_id),
    )
    return row is not None


def mark_handled(session_id: int, watchlist_record_id: int,
                 alert_id: Optional[int], marked_handled_by: int) -> bool:
    """Insert a suppression entry. Returns False if already present (idempotent)."""
    if is_handled(session_id, watchlist_record_id):
        return False
    db.execute(
        """INSERT INTO session_handled_matches
               (session_id, watchlist_record_id, alert_id, marked_handled_by)
           VALUES (?, ?, ?, ?)""",
        (session_id, watchlist_record_id, alert_id, marked_handled_by),
    )
    return True


def list_for_session(session_id: int) -> list:
    return db.query_all(
        """SELECT h.*, w.name AS individual_name, u.name AS handled_by_name
           FROM session_handled_matches h
           LEFT JOIN watchlist_records w ON w.record_id = h.watchlist_record_id
           LEFT JOIN users u ON u.user_id = h.marked_handled_by
           WHERE h.session_id = ?
           ORDER BY h.handled_at DESC""",
        (session_id,),
    )
