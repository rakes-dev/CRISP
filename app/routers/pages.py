"""Page router — serves the server-rendered screens, gated by role.

Screen access follows the frozen UI hierarchy:
  All roles : Login, Dashboard, Live Surveillance, Alerts, Logs
  Operator  : Monitoring Session control, Missing Person, Observation
  Authority : Watchlist Management, Operational Review / Reports
  Admin     : User Management, Monitoring Sessions
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app.config import settings
from app.core import deps, rbac
from app.core.templating import render
from app.recognition.engine import engine
from app.recognition.state import runtime
from app.repositories import (
    alerts as alerts_repo,
    handled as handled_repo,
    logs as logs_repo,
    missing_person as missing_repo,
    observation as observation_repo,
    sessions as sessions_repo,
    users as users_repo,
    watchlist as watchlist_repo,
)

router = APIRouter()


def _redirect_login() -> RedirectResponse:
    return RedirectResponse(url="/login", status_code=303)


@router.get("/")
def root(request: Request):
    return RedirectResponse(url="/dashboard" if deps.current_user(request) else "/login", status_code=303)


@router.get("/login")
def login_page(request: Request, error: int = 0):
    if deps.current_user(request):
        return RedirectResponse(url="/dashboard", status_code=303)
    return render(request, "login.html", error=error)


@router.get("/dashboard")
def dashboard(request: Request, error: str = ""):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    active_sessions = sessions_repo.list_active()
    active = next((s for s in active_sessions if s["session_id"] == runtime.active_session_id), None)
    panel = alerts_repo.list_active_panel(runtime.active_session_id)
    pending = [a for a in panel if a["review_status"] == "Pending Review"]
    return render(
        request, "dashboard.html",
        error=error,
        engine_status=engine.status(),
        active_session=active,
        active_sessions=active_sessions,
        pending_count=len(pending),
        recent_alerts=panel[:8],
        counts={
            "watchlist": len(watchlist_repo.list_all()),
            "missing_active": sum(1 for m in missing_repo.list_all() if m["search_status"] == "Active"),
            "observation_active": sum(1 for o in observation_repo.list_all() if o["status"] == "Active"),
        },
    )


@router.get("/live")
def live_page(request: Request):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    active = sessions_repo.get(runtime.active_session_id) if runtime.active_session_id else None
    return render(request, "live.html", active_session=active, engine_status=engine.status())


@router.get("/watchlist")
def watchlist_page(request: Request):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    if not rbac.can(user["role"], "watchlist_view"):
        return RedirectResponse(url="/dashboard?error=forbidden", status_code=303)
    return render(request, "watchlist.html", records=watchlist_repo.list_all(),
                  engine_status=engine.status())


@router.get("/missing-person")
def missing_person_page(request: Request):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    if not rbac.can(user["role"], "missing_person"):
        return RedirectResponse(url="/dashboard?error=forbidden", status_code=303)
    return render(request, "missing_person.html", searches=missing_repo.list_all(),
                  engine_status=engine.status(), active_session_id=runtime.active_session_id)


@router.get("/observation")
def observation_page(request: Request):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    if not rbac.can(user["role"], "observation"):
        return RedirectResponse(url="/dashboard?error=forbidden", status_code=303)
    return render(request, "observation.html", observations=observation_repo.list_all(),
                  active_session_id=runtime.active_session_id, feed=runtime.snapshot())


@router.get("/alerts")
def alerts_page(request: Request):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    rows = alerts_repo.list_all(match_type=None)
    # Enrich each row for display: an operator-friendly identity name, and whether the
    # individual is already suppressed (Handled) in this alert's session. Handled is a
    # session-suppression flag surfaced in the Actions column — it is NOT an alert state.
    alerts = []
    for row in rows:
        a = dict(row)
        a["source_name"] = alerts_repo.source_name(a["match_type"], a["source_record_id"])
        a["is_handled"] = bool(
            a["match_type"] == "Watchlist" and a["session_id"]
            and handled_repo.is_handled(a["session_id"], a["source_record_id"])
        )
        alerts.append(a)
    return render(request, "alerts.html", alerts=alerts)


@router.get("/sessions")
def sessions_page(request: Request):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    if not rbac.can(user["role"], "session_view"):
        return RedirectResponse(url="/dashboard?error=forbidden", status_code=303)
    sessions = sessions_repo.list_all()
    return render(request, "sessions.html", sessions=sessions)


@router.get("/sessions/{session_id}")
def session_detail_page(request: Request, session_id: int):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    if not rbac.can(user["role"], "session_view"):
        return RedirectResponse(url="/dashboard?error=forbidden", status_code=303)
    session = sessions_repo.get(session_id)
    if not session:
        return RedirectResponse(url="/sessions", status_code=303)
    return render(
        request, "session_detail.html",
        session=session,
        handled=handled_repo.list_for_session(session_id),
        alerts=alerts_repo.list_all(session_id=session_id),
    )


@router.get("/reports")
def reports_page(request: Request):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    if not rbac.can(user["role"], "reports"):
        return RedirectResponse(url="/dashboard?error=forbidden", status_code=303)
    return render(request, "reports.html", sessions=sessions_repo.list_all())


@router.get("/users")
def users_page(request: Request):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    if not rbac.can(user["role"], "users_manage"):
        return RedirectResponse(url="/dashboard?error=forbidden", status_code=303)
    return render(request, "users.html", users=users_repo.list_users())


@router.get("/logs")
def logs_page(request: Request, event_type: str = "", session_id: str = ""):
    user = deps.current_user(request)
    if not user:
        return _redirect_login()
    if not rbac.can(user["role"], "logs"):
        return RedirectResponse(url="/dashboard?error=forbidden", status_code=303)
    sid = int(session_id) if session_id.isdigit() else None
    entries = logs_repo.list_logs(event_type=event_type or None, session_id=sid)
    return render(request, "logs.html", entries=entries,
                  event_types=logs_repo.distinct_event_types(),
                  sessions=sessions_repo.list_all(),
                  selected_type=event_type, selected_session=session_id)
