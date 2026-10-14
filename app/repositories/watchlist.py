"""Watchlist records repository.

Stores the embedding-first reference data: a reference image (display only) plus the
512-dim buffalo_l embedding used for matching.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from app.database import db
from app.recognition.matcher import Target, embedding_from_json, embedding_to_json


def create(name: str, basic_information: str, reference_image_path: Optional[str],
           embedding: Optional[np.ndarray], registered_by: int) -> int:
    emb_json = embedding_to_json(embedding) if embedding is not None else None
    return db.execute(
        """INSERT INTO watchlist_records
               (name, basic_information, reference_image_path, face_embedding, registered_by)
           VALUES (?, ?, ?, ?, ?)""",
        (name, basic_information, reference_image_path, emb_json, registered_by),
    )


def update(record_id: int, name: str, basic_information: str,
           reference_image_path: Optional[str] = None,
           embedding: Optional[np.ndarray] = None) -> None:
    if reference_image_path is not None and embedding is not None:
        db.execute(
            """UPDATE watchlist_records
               SET name = ?, basic_information = ?, reference_image_path = ?, face_embedding = ?
               WHERE record_id = ?""",
            (name, basic_information, reference_image_path, embedding_to_json(embedding), record_id),
        )
    else:
        db.execute(
            "UPDATE watchlist_records SET name = ?, basic_information = ? WHERE record_id = ?",
            (name, basic_information, record_id),
        )


def hard_delete(record_id: int, deleted_by: int) -> Optional[dict]:
    """Controlled, fully-auditable hard delete of a watchlist record.

    Removes the record and every dependent row in one transaction, child-first, with
    foreign-key enforcement left ON the entire time (no cascade, no PRAGMA disabling).
    The audit log is written inside the same transaction, so a rollback leaves no trace
    of a "deletion" that did not actually happen.

    Dependency graph torn down (children before parents):
        session_handled_matches  (FK -> watchlist_records, FK -> alerts)
        logs.related_alert_id     (FK -> alerts)  -> detached (set NULL), history kept
        alerts                    (Watchlist match for this record)
        snapshots                 (only those left orphaned by the deleted alerts)
        watchlist_records         (the record itself)

    Returns a summary including the on-disk file paths to remove *after* commit, or
    None if the record does not exist. Raises (and rolls back) on any failure.
    """
    with db.transaction() as conn:
        rec = conn.execute(
            "SELECT * FROM watchlist_records WHERE record_id = ?", (record_id,)
        ).fetchone()
        if rec is None:
            return None

        # 1. Dependent Watchlist alerts (polymorphic link: match_type + source_record_id).
        alert_rows = conn.execute(
            "SELECT alert_id, snapshot_id FROM alerts WHERE match_type = 'Watchlist' AND source_record_id = ?",
            (record_id,),
        ).fetchall()
        alert_ids = [r["alert_id"] for r in alert_rows]
        snapshot_ids = {r["snapshot_id"] for r in alert_rows if r["snapshot_id"] is not None}

        # 2. Handled-suppression entries — by this record, and by any of its alerts.
        handled_count = conn.execute(
            "SELECT COUNT(*) AS c FROM session_handled_matches WHERE watchlist_record_id = ?",
            (record_id,),
        ).fetchone()["c"]
        conn.execute(
            "DELETE FROM session_handled_matches WHERE watchlist_record_id = ?", (record_id,)
        )

        if alert_ids:
            placeholders = ",".join("?" * len(alert_ids))
            conn.execute(
                f"DELETE FROM session_handled_matches WHERE alert_id IN ({placeholders})",
                alert_ids,
            )
            # 3. Preserve the audit trail: detach historical log lines from these alerts
            #    rather than deleting the log history.
            conn.execute(
                f"UPDATE logs SET related_alert_id = NULL WHERE related_alert_id IN ({placeholders})",
                alert_ids,
            )
            # 4. Now the alerts have no inbound references — delete them.
            conn.execute(f"DELETE FROM alerts WHERE alert_id IN ({placeholders})", alert_ids)

        # 5. Remove snapshots left orphaned by the deleted alerts (and collect their files).
        snapshot_files: list[str] = []
        removed_snapshots = 0
        for sid in snapshot_ids:
            still_used = conn.execute(
                "SELECT 1 FROM alerts WHERE snapshot_id = ? LIMIT 1", (sid,)
            ).fetchone()
            if still_used is None:
                srow = conn.execute(
                    "SELECT image_path FROM snapshots WHERE snapshot_id = ?", (sid,)
                ).fetchone()
                if srow and srow["image_path"]:
                    snapshot_files.append(srow["image_path"])
                conn.execute("DELETE FROM snapshots WHERE snapshot_id = ?", (sid,))
                removed_snapshots += 1

        # 6. Finally remove the watchlist record itself.
        conn.execute("DELETE FROM watchlist_records WHERE record_id = ?", (record_id,))

        # 7. Audit log — written inside the same transaction so it is atomic with the delete.
        details = (
            f"Permanently deleted watchlist record #{record_id} '{rec['name']}' — "
            f"removed {len(alert_ids)} alert(s), {handled_count} handled entr(ies), "
            f"{removed_snapshots} orphaned snapshot(s)"
        )
        conn.execute(
            "INSERT INTO logs (user_id, event_type, event_details) VALUES (?, 'watchlist', ?)",
            (deleted_by, details),
        )

    return {
        "name": rec["name"],
        "reference_image": rec["reference_image_path"],
        "snapshot_files": snapshot_files,
        "alerts_removed": len(alert_ids),
        "handled_removed": handled_count,
        "snapshots_removed": removed_snapshots,
    }


def get(record_id: int):
    return db.query_one("SELECT * FROM watchlist_records WHERE record_id = ?", (record_id,))


def list_all() -> list:
    return db.query_all(
        """SELECT w.*, u.name AS registered_by_name,
                  CASE WHEN w.face_embedding IS NOT NULL THEN 1 ELSE 0 END AS has_embedding
           FROM watchlist_records w
           LEFT JOIN users u ON u.user_id = w.registered_by
           ORDER BY w.created_at DESC"""
    )


def load_targets() -> list[Target]:
    """Active target set for Watchlist Identification: every record with an embedding."""
    rows = db.query_all(
        "SELECT record_id, name, face_embedding FROM watchlist_records WHERE face_embedding IS NOT NULL"
    )
    targets: list[Target] = []
    for r in rows:
        emb = embedding_from_json(r["face_embedding"])
        if emb is not None:
            targets.append(Target(record_id=r["record_id"], embedding=emb, name=r["name"]))
    return targets
