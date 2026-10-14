"""Alerts repository — the shared alert lifecycle [v1.1].

Pending Review -> Confirmed / Dismissed -> Acknowledged -> Archived. One table serves
all three workflows (polymorphic by match_type + source_record_id).
"""
from __future__ import annotations

from typing import Optional

from app.database import db

_SELECT = """
    SELECT a.*, sn.image_path AS snapshot_path, u.name AS reviewed_by_name,
           s.session_name
    FROM alerts a
    LEFT JOIN snapshots sn ON sn.snapshot_id = a.snapshot_id
    LEFT JOIN users u ON u.user_id = a.reviewed_by
    LEFT JOIN monitoring_sessions s ON s.session_id = a.session_id
"""


def create(match_type: str, source_record_id: int, confidence_score: float,
           reference_image: Optional[str], snapshot_id: Optional[int],
           session_id: Optional[int]) -> int:
    return db.execute(
        """INSERT INTO alerts
               (match_type, source_record_id, confidence_score, reference_image, snapshot_id, session_id)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (match_type, source_record_id, confidence_score, reference_image, snapshot_id, session_id),
    )


def get(alert_id: int):
    return db.query_one(_SELECT + " WHERE a.alert_id = ?", (alert_id,))


def set_review(alert_id: int, status: str, reviewed_by: int) -> None:
    db.execute(
        "UPDATE alerts SET review_status = ?, reviewed_by = ?, reviewed_at = CURRENT_TIMESTAMP WHERE alert_id = ?",
        (status, reviewed_by, alert_id),
    )


def acknowledge(alert_id: int) -> None:
    db.execute(
        "UPDATE alerts SET acknowledged = 1, acknowledged_at = CURRENT_TIMESTAMP WHERE alert_id = ?",
        (alert_id,),
    )


def archive(alert_id: int) -> dict:
    """Archive an alert and, where applicable, complete its workflow atomically.

    Missing Person / Observation alerts drive a real workflow: archiving a *Confirmed*
    one completes it and deactivates further work — the search or observation is set to
    'Resolved' so the shared recognition worker stops matching it. Watchlist alerts are
    NOT completed here: their record must remain active for future sessions, and their
    suppression is handled separately (session-scoped Handled).

    Everything runs in one transaction so the alert flag and the record status can never
    disagree. Returns a summary describing what was completed.
    """
    with db.transaction() as conn:
        a = conn.execute(
            "SELECT match_type, source_record_id, review_status FROM alerts WHERE alert_id = ?",
            (alert_id,),
        ).fetchone()
        if a is None:
            return {"archived": False, "completed": None}

        conn.execute("UPDATE alerts SET archived = 1 WHERE alert_id = ?", (alert_id,))

        completed = None
        if a["review_status"] == "Confirmed":
            if a["match_type"] == "Missing Person":
                conn.execute(
                    "UPDATE missing_person_records SET search_status = 'Resolved', "
                    "resolved_at = CURRENT_TIMESTAMP WHERE search_id = ? AND search_status = 'Active'",
                    (a["source_record_id"],),
                )
                completed = "missing_person"
            elif a["match_type"] == "Observation Watchlist":
                conn.execute(
                    "UPDATE observation_watchlist_records SET status = 'Resolved', "
                    "resolved_at = CURRENT_TIMESTAMP WHERE observation_id = ? AND status = 'Active'",
                    (a["source_record_id"],),
                )
                completed = "observation"

        return {"archived": True, "completed": completed, "match_type": a["match_type"]}


def list_pending(session_id: Optional[int] = None) -> list:
    if session_id:
        return db.query_all(
            _SELECT + " WHERE a.review_status = 'Pending Review' AND a.session_id = ? ORDER BY a.created_at DESC",
            (session_id,),
        )
    return db.query_all(
        _SELECT + " WHERE a.review_status = 'Pending Review' ORDER BY a.created_at DESC"
    )


def list_active_panel(session_id: Optional[int] = None) -> list:
    """Alerts relevant to the review panel: not archived."""
    if session_id:
        return db.query_all(
            _SELECT + " WHERE a.archived = 0 AND a.session_id = ? ORDER BY a.created_at DESC LIMIT 100",
            (session_id,),
        )
    return db.query_all(_SELECT + " WHERE a.archived = 0 ORDER BY a.created_at DESC LIMIT 100")


def list_all(session_id: Optional[int] = None, match_type: Optional[str] = None) -> list:
    clauses, params = [], []
    if session_id:
        clauses.append("a.session_id = ?")
        params.append(session_id)
    if match_type:
        clauses.append("a.match_type = ?")
        params.append(match_type)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return db.query_all(_SELECT + f" {where} ORDER BY a.created_at DESC LIMIT 300", params)


def recently_alerted(match_type: str, source_record_id: int, session_id: int, within_seconds: int) -> bool:
    """Debounce: has a pending/recent alert for this target been raised lately?"""
    row = db.query_one(
        """SELECT 1 FROM alerts
           WHERE match_type = ? AND source_record_id = ? AND session_id = ?
             AND created_at >= datetime('now', ?)
           LIMIT 1""",
        (match_type, source_record_id, session_id, f"-{within_seconds} seconds"),
    )
    return row is not None


def source_name(match_type: str, source_record_id: int) -> str:
    if match_type == "Watchlist":
        r = db.query_one("SELECT name FROM watchlist_records WHERE record_id = ?", (source_record_id,))
        return r["name"] if r else f"Record #{source_record_id}"
    if match_type == "Missing Person":
        r = db.query_one("SELECT name FROM missing_person_records WHERE search_id = ?", (source_record_id,))
        return (r["name"] if r and r["name"] else f"Search #{source_record_id}")
    r = db.query_one("SELECT label FROM observation_watchlist_records WHERE observation_id = ?", (source_record_id,))
    return (r["label"] if r and r["label"] else f"Observation #{source_record_id}")
