"""Watchlist Management router (Module 2) — Authority role.

Add / update / delete / view records. On image upload the validated engine computes
the 512-dim embedding that Watchlist Identification will match against.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse

from app.config import settings
from app.core import deps, media
from app.repositories import logs as logs_repo
from app.repositories import watchlist as watchlist_repo

router = APIRouter()

_AUTHORITY = deps.require_permission("watchlist_manage")


@router.post("/watchlist/create")
async def create_record(
    request: Request,
    name: str = Form(...),
    basic_information: str = Form(""),
    image: UploadFile = File(None),
    user=Depends(_AUTHORITY),
):
    image_path, embedding = None, None
    if image is not None and image.filename:
        data = await image.read()
        if data:
            ext = image.filename.rsplit(".", 1)[-1] if "." in image.filename else "jpg"
            image_path = media.save_reference_image(data, "watchlist", ext)
            embedding = media.embedding_from_bytes(data)
    record_id = watchlist_repo.create(name.strip(), basic_information.strip(),
                                      image_path, embedding, user["user_id"])
    logs_repo.write("watchlist", f"Registered watchlist record '{name}' (#{record_id})"
                    + ("" if embedding is not None else " — no face embedding"),
                    user_id=user["user_id"])
    return RedirectResponse(url="/watchlist", status_code=303)


@router.post("/watchlist/{record_id}/update")
async def update_record(
    request: Request,
    record_id: int,
    name: str = Form(...),
    basic_information: str = Form(""),
    image: UploadFile = File(None),
    user=Depends(_AUTHORITY),
):
    image_path, embedding = None, None
    if image is not None and image.filename:
        data = await image.read()
        if data:
            ext = image.filename.rsplit(".", 1)[-1] if "." in image.filename else "jpg"
            image_path = media.save_reference_image(data, "watchlist", ext)
            embedding = media.embedding_from_bytes(data)
    watchlist_repo.update(record_id, name.strip(), basic_information.strip(), image_path, embedding)
    logs_repo.write("watchlist", f"Updated watchlist record #{record_id}", user_id=user["user_id"])
    return RedirectResponse(url="/watchlist", status_code=303)


@router.post("/watchlist/{record_id}/delete")
def delete_record(request: Request, record_id: int, user=Depends(_AUTHORITY)):
    # The DB teardown (dependents + record + audit log) is one atomic transaction.
    result = watchlist_repo.hard_delete(record_id, user["user_id"])
    if result is None:
        return RedirectResponse(url="/watchlist?error=not_found", status_code=303)
    # Only after a successful commit do we remove files from disk (filesystem ops
    # can't join a SQL transaction; doing them post-commit keeps the DB authoritative).
    media.delete_media_file(result["reference_image"])
    for snapshot_path in result["snapshot_files"]:
        media.delete_media_file(snapshot_path)
    return RedirectResponse(url="/watchlist", status_code=303)
