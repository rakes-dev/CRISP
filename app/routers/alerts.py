"""Alert System router (Modules 3/4/5/6) — the shared human-in-the-loop layer.

Serves pending candidate matches to the verification popup, records Confirm / Dismiss,
Acknowledge and Archive across the lifecycle, and applies Mark-as-Handled session
suppression for Watchlist matches only.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.config import settings
from app.core import deps
from app.recognition.state import runtime
from app.repositories import alerts as alerts_repo
from app.repositories import handled as handled_repo
from app.repositories import logs as logs_repo

router = APIRouter()


def _ack_archive_error(a) -> str | None:
    """Return an error message if Acknowledge/Archive isn't valid for this alert.

    Enforces the intended per-type lifecycle server-side (so it can't be bypassed via a
    crafted request): a pending alert must be reviewed first, and Confirmed Watchlist
    alerts use Handled in Session — never Acknowledge/Archive.
    """
    if a["review_status"] == "Pending Review":
        return "Review the alert (Confirm or Dismiss) before acknowledging or archiving."
    if a["match_type"] == "Watchlist" and a["review_status"] == "Confirmed":
        return "Confirmed Watchlist alerts use Handled in Session, not Acknowledge/Archive."
    return None


def _serialise(a) -> dict:
    return {
        "alert_id": a["alert_id"],
        "match_type": a["match_type"],
        "source_record_id": a["source_record_id"],
        "source_name": alerts_repo.source_name(a["match_type"], a["source_record_id"]),
        "confidence": a["confidence_score"],
        "review_status": a["review_status"],
        "acknowledged": bool(a["acknowledged"]),
        "archived": bool(a["archived"]),
        "reviewed_by_name": a["reviewed_by_name"],
        "session_id": a["session_id"],
        "reference_image": f"/media/{a['reference_image']}" if a["reference_image"] else None,
        "snapshot": f"/media/{a['snapshot_path']}" if a["snapshot_path"] else None,
        "is_handled": (
            a["match_type"] == "Watchlist" and a["session_id"] is not None
            and handled_repo.is_handled(a["session_id"], a["source_record_id"])
        ),
        "created_at": str(a["created_at"]),
    }


@router.get("/api/alerts/pending")
def pending_alerts(request: Request, user=Depends(deps.require_login)):
    rows = alerts_repo.list_pending(runtime.active_session_id)
    return JSONResponse({"alerts": [_serialise(a) for a in rows]})


@router.get("/api/alerts/panel")
def panel_alerts(request: Request, user=Depends(deps.require_login)):
    rows = alerts_repo.list_active_panel(runtime.active_session_id)
    return JSONResponse({"alerts": [_serialise(a) for a in rows]})


@router.post("/api/alerts/{alert_id}/confirm")
def confirm_alert(request: Request, alert_id: int, user=Depends(deps.require_login)):
    a = alerts_repo.get(alert_id)
    if not a:
        return JSONResponse({"error": "not found"}, status_code=404)
    alerts_repo.set_review(alert_id, "Confirmed", user["user_id"])
    logs_repo.write("alert", f"Confirmed {a['match_type']} match (confidence {a['confidence_score']:.3f})",
                    user_id=user["user_id"], session_id=a["session_id"], related_alert_id=alert_id)
    return JSONResponse(_serialise(alerts_repo.get(alert_id)))


@router.post("/api/alerts/{alert_id}/dismiss")
def dismiss_alert(request: Request, alert_id: int, user=Depends(deps.require_login)):
    a = alerts_repo.get(alert_id)
    if not a:
        return JSONResponse({"error": "not found"}, status_code=404)
    alerts_repo.set_review(alert_id, "Dismissed", user["user_id"])
    logs_repo.write("alert", f"Dismissed {a['match_type']} match", user_id=user["user_id"],
                    session_id=a["session_id"], related_alert_id=alert_id)
    return JSONResponse(_serialise(alerts_repo.get(alert_id)))


@router.post("/api/alerts/{alert_id}/acknowledge")
def acknowledge_alert(request: Request, alert_id: int, user=Depends(deps.require_login)):
    a = alerts_repo.get(alert_id)
    if not a:
        return JSONResponse({"error": "not found"}, status_code=404)
    err = _ack_archive_error(a)
    if err:
        return JSONResponse({"error": err}, status_code=400)
    alerts_repo.acknowledge(alert_id)
    # Acknowledge records receipt only — the search / observation keeps running.
    logs_repo.write("alert", f"Acknowledged {a['match_type']} alert (workflow continues)",
                    user_id=user["user_id"], session_id=a["session_id"], related_alert_id=alert_id)
    return JSONResponse(_serialise(alerts_repo.get(alert_id)))


@router.post("/api/alerts/{alert_id}/archive")
def archive_alert(request: Request, alert_id: int, user=Depends(deps.require_login)):
    a = alerts_repo.get(alert_id)
    if not a:
        return JSONResponse({"error": "not found"}, status_code=404)
    err = _ack_archive_error(a)
    if err:
        return JSONResponse({"error": err}, status_code=400)
    result = alerts_repo.archive(alert_id)
    detail = f"Archived {a['match_type']} alert"
    if result.get("completed") == "missing_person":
        detail = (f"Archived Missing Person alert — search #{a['source_record_id']} completed "
                  f"(Resolved); further searching deactivated")
    elif result.get("completed") == "observation":
        detail = (f"Archived Observation Watchlist alert — observation #{a['source_record_id']} "
                  f"completed (Resolved); further monitoring deactivated")
    logs_repo.write("alert", detail, user_id=user["user_id"],
                    session_id=a["session_id"], related_alert_id=alert_id)
    return JSONResponse({"ok": True, "completed": result.get("completed")})


@router.post("/api/alerts/{alert_id}/handled")
def mark_handled(request: Request, alert_id: int, user=Depends(deps.require_login)):
    """Mark a confirmed Watchlist match Handled -> session-scoped suppression."""
    a = alerts_repo.get(alert_id)
    if not a:
        return JSONResponse({"error": "not found"}, status_code=404)
    if a["match_type"] != "Watchlist":
        return JSONResponse({"error": "Handled applies to Watchlist matches only"}, status_code=400)
    if a["review_status"] != "Confirmed":
        return JSONResponse({"error": "Confirm the match before marking Handled"}, status_code=400)
    if a["session_id"] is None:
        return JSONResponse({"error": "Alert has no session context"}, status_code=400)
    created = handled_repo.mark_handled(a["session_id"], a["source_record_id"], alert_id, user["user_id"])
    if created:
        logs_repo.write(
            "handled",
            f"Marked '{alerts_repo.source_name('Watchlist', a['source_record_id'])}' Handled "
            f"in session #{a['session_id']} (watchlist record unchanged)",
            user_id=user["user_id"], session_id=a["session_id"], related_alert_id=alert_id,
        )
    return JSONResponse({"ok": True, "already_handled": not created})
