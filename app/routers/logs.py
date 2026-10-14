"""Logging & Audit router (Module 7).

The audit trail is written by every module via the logs repository; the page view is
served by the pages router. This router exposes a small JSON API for the dashboard /
review tooling to pull recent activity without a full page render.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.core import deps
from app.recognition.state import runtime
from app.repositories import logs as logs_repo

router = APIRouter()


@router.get("/api/logs/recent")
def recent_logs(request: Request, limit: int = 25, user=Depends(deps.require_permission("logs"))):
    rows = logs_repo.list_logs(session_id=runtime.active_session_id, limit=limit)
    return JSONResponse({
        "logs": [
            {
                "timestamp": str(r["timestamp"]),
                "event_type": r["event_type"],
                "event_details": r["event_details"],
                "user_name": r["user_name"],
                "session_name": r["session_name"],
            }
            for r in rows
        ]
    })
