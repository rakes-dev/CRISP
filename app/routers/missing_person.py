"""Missing Person Search router (Module 4) — Operator role.

Upload a reference image -> create a temporary Active search target (embedded by the
engine) -> the shared worker matches it -> operator transitions Resolved / Cancelled.
Runs inside the active session for context; not subject to Handled suppression.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse

from app.config import settings
from app.core import deps, media
from app.recognition.state import runtime
from app.repositories import logs as logs_repo
from app.repositories import missing_person as missing_repo

router = APIRouter()
_OPERATOR = deps.require_permission("missing_person")


@router.post("/missing-person/create")
async def create_search(
    request: Request,
    name: str = Form(""),
    image: UploadFile = File(...),
    user=Depends(_OPERATOR),
):
    data = await image.read()
    if not data:
        return RedirectResponse(url="/missing-person?error=no_image", status_code=303)
    ext = image.filename.rsplit(".", 1)[-1] if image.filename and "." in image.filename else "jpg"
    image_path = media.save_reference_image(data, "missing", ext)
    embedding = media.embedding_from_bytes(data)
    search_id = missing_repo.create(name.strip() or None, image_path, embedding,
                                    runtime.active_session_id, user["user_id"])
    logs_repo.write("search",
                    f"Started missing-person search #{search_id}"
                    + (f" for '{name}'" if name.strip() else "")
                    + ("" if embedding is not None else " — no face embedding"),
                    user_id=user["user_id"], session_id=runtime.active_session_id)
    return RedirectResponse(url="/missing-person", status_code=303)


@router.post("/missing-person/{search_id}/status")
def set_status(
    request: Request,
    search_id: int,
    status: str = Form(...),
    user=Depends(_OPERATOR),
):
    if status not in ("Active", "Resolved", "Cancelled"):
        return RedirectResponse(url="/missing-person?error=bad_status", status_code=303)
    missing_repo.set_status(search_id, status)
    logs_repo.write("search", f"Missing-person search #{search_id} -> {status}",
                    user_id=user["user_id"], session_id=runtime.active_session_id)
    return RedirectResponse(url="/missing-person", status_code=303)
