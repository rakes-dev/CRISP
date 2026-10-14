"""Observation Watchlist router (Module 5) — Operator role.

Entries originate from human observation and operator action only: the operator
captures the current face from the live feed and enters a reason. The engine embeds
the captured face; the shared worker monitors future appearances. Own lifecycle
(Active / Resolved / Cancelled); not subject to Handled suppression.

CRISP never creates these automatically — no behaviour, threat, or suspicious-activity
analysis is involved.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from app.config import settings
from app.core import deps
from app.recognition.engine import engine
from app.recognition.matcher import embedding_to_json  # noqa: F401 (kept for clarity)
from app.recognition.state import runtime
from app.repositories import logs as logs_repo
from app.repositories import observation as observation_repo

router = APIRouter()
_OPERATOR = deps.require_permission("observation")


def _capture_current_face():
    """Return (snapshot_rel_path, embedding) for the largest face in the live frame."""
    frame = runtime.get_frame()
    if frame is None:
        return None, None
    faces = engine.detect_faces(frame)
    if not faces:
        return None, None
    face = max(faces, key=lambda f: f.width * f.height)
    snapshot_rel = None
    try:
        import cv2

        x1, y1, x2, y2 = face.bbox
        h, w = frame.shape[:2]
        crop = frame[max(0, y1):min(h, y2), max(0, x1):min(w, x2)]
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"observation_{ts}.jpg"
        cv2.imwrite(str(settings.SNAPSHOT_DIR / filename), crop if crop.size else frame)
        snapshot_rel = f"snapshots/{filename}"
    except Exception:
        snapshot_rel = None
    return snapshot_rel, face.embedding


@router.post("/observation/create")
def create_observation(
    request: Request,
    label: str = Form(""),
    observation_reason: str = Form(...),
    user=Depends(_OPERATOR),
):
    if not observation_reason.strip():
        return RedirectResponse(url="/observation?error=no_reason", status_code=303)
    snapshot_rel, embedding = _capture_current_face()
    if embedding is None:
        return RedirectResponse(url="/observation?error=no_face", status_code=303)
    observation_id = observation_repo.create(
        label.strip() or None, snapshot_rel or "", embedding,
        observation_reason.strip(), runtime.active_session_id, user["user_id"],
    )
    logs_repo.write("observation",
                    f"Created observation entry #{observation_id} (reason: {observation_reason.strip()})",
                    user_id=user["user_id"], session_id=runtime.active_session_id)
    return RedirectResponse(url="/observation", status_code=303)


@router.post("/observation/{observation_id}/status")
def set_status(
    request: Request,
    observation_id: int,
    status: str = Form(...),
    user=Depends(_OPERATOR),
):
    if status not in ("Active", "Resolved", "Cancelled"):
        return RedirectResponse(url="/observation?error=bad_status", status_code=303)
    observation_repo.set_status(observation_id, status)
    logs_repo.write("observation", f"Observation #{observation_id} -> {status}",
                    user_id=user["user_id"], session_id=runtime.active_session_id)
    return RedirectResponse(url="/observation", status_code=303)
