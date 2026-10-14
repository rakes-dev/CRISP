"""Monitoring Session router [v1.2].

Operators start/select/end a session; an active session is required before
surveillance runs. Admins may also end sessions. The active session is mirrored into
runtime state so the recognition worker and live feed know which operation to stamp.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.config import settings
from app.core import deps
from app.recognition.state import runtime
from app.repositories import logs as logs_repo
from app.repositories import sessions as sessions_repo

router = APIRouter()


@router.post("/sessions/start")
def start_session(
    request: Request,
    session_name: str = Form(...),
    location_venue: str = Form(""),
    session_type: str = Form(""),
    user=Depends(deps.require_permission("session_start")),
):
    session_id = sessions_repo.create(session_name.strip(), location_venue.strip(),
                                      session_type.strip(), user["user_id"])
    runtime.set_active_session(session_id)
    logs_repo.write("session", f"Started session '{session_name}' ({location_venue})",
                    user_id=user["user_id"], session_id=session_id)
    return RedirectResponse(url="/live", status_code=303)


@router.post("/sessions/select")
def select_session(
    request: Request,
    session_id: int = Form(...),
    user=Depends(deps.require_permission("session_start")),
):
    if sessions_repo.is_active(session_id):
        runtime.set_active_session(session_id)
        logs_repo.write("session", f"Resumed session #{session_id}",
                        user_id=user["user_id"], session_id=session_id)
    return RedirectResponse(url="/live", status_code=303)


@router.post("/sessions/end")
def end_session(
    request: Request,
    session_id: int = Form(...),
    user=Depends(deps.require_permission("session_end")),
):
    sessions_repo.end(session_id)
    if runtime.active_session_id == session_id:
        runtime.set_active_session(None)
        runtime.set_surveillance(False)
    logs_repo.write("session", f"Ended session #{session_id}",
                    user_id=user["user_id"], session_id=session_id)
    referer = request.headers.get("referer", "/dashboard")
    target = "/sessions" if "/sessions" in referer else "/dashboard"
    return RedirectResponse(url=target, status_code=303)


@router.get("/api/sessions/active")
def active_session(request: Request, user=Depends(deps.require_login)):
    sid = runtime.active_session_id
    session = sessions_repo.get(sid) if sid else None
    return JSONResponse({
        "active_session_id": sid,
        "session_name": session["session_name"] if session else None,
        "location_venue": session["location_venue"] if session else None,
        "status": session["status"] if session else None,
        "surveillance_active": runtime.surveillance_active,
    })
