"""Missing Person Search repository.

Own lifecycle (Active / Resolved / Cancelled); not subject to Handled suppression.
Active searches form this workflow's target set.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from app.database import db
from app.recognition.matcher import Target, embedding_from_json, embedding_to_json


def create(name: Optional[str], reference_image_path: str, embedding: Optional[np.ndarray],
           session_id: Optional[int], created_by: int) -> int:
    emb_json = embedding_to_json(embedding) if embedding is not None else None
    return db.execute(
        """INSERT INTO missing_person_records
               (name, reference_image_path, face_embedding, search_status, session_id, created_by)
           VALUES (?, ?, ?, 'Active', ?, ?)""",
        (name, reference_image_path, emb_json, session_id, created_by),
    )


def get(search_id: int):
    return db.query_one(
        """SELECT m.*, u.name AS created_by_name, s.session_name
           FROM missing_person_records m
           LEFT JOIN users u ON u.user_id = m.created_by
           LEFT JOIN monitoring_sessions s ON s.session_id = m.session_id
           WHERE m.search_id = ?""",
        (search_id,),
    )


def set_status(search_id: int, status: str) -> None:
    if status in ("Resolved", "Cancelled"):
        db.execute(
            "UPDATE missing_person_records SET search_status = ?, resolved_at = CURRENT_TIMESTAMP WHERE search_id = ?",
            (status, search_id),
        )
    else:
        db.execute(
            "UPDATE missing_person_records SET search_status = ?, resolved_at = NULL WHERE search_id = ?",
            (status, search_id),
        )


def list_all() -> list:
    return db.query_all(
        """SELECT m.*, u.name AS created_by_name, s.session_name
           FROM missing_person_records m
           LEFT JOIN users u ON u.user_id = m.created_by
           LEFT JOIN monitoring_sessions s ON s.session_id = m.session_id
           ORDER BY m.created_at DESC"""
    )


def load_targets() -> list[Target]:
    """Active searches with an embedding."""
    rows = db.query_all(
        """SELECT search_id, name, face_embedding FROM missing_person_records
           WHERE search_status = 'Active' AND face_embedding IS NOT NULL"""
    )
    targets: list[Target] = []
    for r in rows:
        emb = embedding_from_json(r["face_embedding"])
        if emb is not None:
            targets.append(Target(record_id=r["search_id"], embedding=emb, name=r["name"] or f"Search #{r['search_id']}"))
    return targets
