"""Observation Watchlist repository.

Entries originate from human observation and operator action only — captured from the
live feed with an operator-entered reason. Own lifecycle (Active / Resolved /
Cancelled); not subject to Handled suppression.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from app.database import db
from app.recognition.matcher import Target, embedding_from_json, embedding_to_json


def create(label: Optional[str], snapshot_image: str, embedding: Optional[np.ndarray],
           observation_reason: str, session_id: Optional[int], created_by: int) -> int:
    emb_json = embedding_to_json(embedding) if embedding is not None else None
    return db.execute(
        """INSERT INTO observation_watchlist_records
               (label, snapshot_image, face_embedding, observation_reason, status, session_id, created_by)
           VALUES (?, ?, ?, ?, 'Active', ?, ?)""",
        (label, snapshot_image, emb_json, observation_reason, session_id, created_by),
    )


def get(observation_id: int):
    return db.query_one(
        """SELECT o.*, u.name AS created_by_name, s.session_name
           FROM observation_watchlist_records o
           LEFT JOIN users u ON u.user_id = o.created_by
           LEFT JOIN monitoring_sessions s ON s.session_id = o.session_id
           WHERE o.observation_id = ?""",
        (observation_id,),
    )


def set_status(observation_id: int, status: str) -> None:
    if status in ("Resolved", "Cancelled"):
        db.execute(
            "UPDATE observation_watchlist_records SET status = ?, resolved_at = CURRENT_TIMESTAMP WHERE observation_id = ?",
            (status, observation_id),
        )
    else:
        db.execute(
            "UPDATE observation_watchlist_records SET status = ?, resolved_at = NULL WHERE observation_id = ?",
            (status, observation_id),
        )


def list_all() -> list:
    return db.query_all(
        """SELECT o.*, u.name AS created_by_name, s.session_name
           FROM observation_watchlist_records o
           LEFT JOIN users u ON u.user_id = o.created_by
           LEFT JOIN monitoring_sessions s ON s.session_id = o.session_id
           ORDER BY o.created_at DESC"""
    )


def load_targets() -> list[Target]:
    rows = db.query_all(
        """SELECT observation_id, label, face_embedding FROM observation_watchlist_records
           WHERE status = 'Active' AND face_embedding IS NOT NULL"""
    )
    targets: list[Target] = []
    for r in rows:
        emb = embedding_from_json(r["face_embedding"])
        if emb is not None:
            targets.append(Target(record_id=r["observation_id"], embedding=emb,
                                  name=r["label"] or f"Observation #{r['observation_id']}"))
    return targets
