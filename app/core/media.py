"""Media helpers — save uploaded images and compute enrollment embeddings.

Reference images are stored for enrollment and side-by-side verification only;
recognition operates on the embedding produced here by the validated engine.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

import numpy as np

from app.config import settings
from app.recognition.engine import engine


def save_reference_image(data: bytes, prefix: str, ext: str = "jpg") -> str:
    settings.REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe_ext = (ext or "jpg").lower().lstrip(".")
    if safe_ext not in ("jpg", "jpeg", "png", "webp", "bmp"):
        safe_ext = "jpg"
    filename = f"{prefix}_{ts}.{safe_ext}"
    (settings.REFERENCE_DIR / filename).write_bytes(data)
    return f"reference/{filename}"


def decode_image(data: bytes) -> Optional[np.ndarray]:
    try:
        import cv2

        arr = np.frombuffer(data, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)
    except Exception:
        return None


def embedding_from_bytes(data: bytes) -> Optional[np.ndarray]:
    """Compute the primary-face embedding from raw image bytes, or None."""
    if not engine.is_available():
        return None
    img = decode_image(data)
    if img is None:
        return None
    return engine.embed_primary_face(img)


def delete_media_file(rel_path: Optional[str]) -> bool:
    """Delete a stored media file by its DB-relative path (e.g. 'reference/x.jpg').

    Best-effort and path-guarded: only removes files that resolve to inside MEDIA_DIR.
    Called after a successful DB commit, never as part of the SQL transaction.
    """
    if not rel_path:
        return False
    try:
        media_root = settings.MEDIA_DIR.resolve()
        target = (settings.MEDIA_DIR / rel_path).resolve()
        if media_root not in target.parents or not target.is_file():
            return False
        target.unlink()
        return True
    except OSError:
        return False
