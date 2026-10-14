"""Snapshots repository [v1.1] — matched frames stored for audit and verification."""
from __future__ import annotations

from typing import Optional

from app.database import db


def create(image_path: str, match_type: Optional[str] = None) -> int:
    return db.execute(
        "INSERT INTO snapshots (image_path, match_type) VALUES (?, ?)",
        (image_path, match_type),
    )


def get(snapshot_id: int):
    return db.query_one("SELECT * FROM snapshots WHERE snapshot_id = ?", (snapshot_id,))
