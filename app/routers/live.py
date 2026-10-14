"""Live Surveillance router (Module 3 feed side).

Streams the single BWC-simulated feed with detection overlays, and exposes
surveillance start/stop (gated by an active Monitoring Session) plus a status API the
dashboard polls for feed health and the active session.
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

from app.config import settings
from app.core import deps
from app.recognition import state
from app.recognition.camera import annotate_frame
from app.recognition.engine import engine
from app.recognition.state import runtime
from app.repositories import logs as logs_repo
from app.repositories import sessions as sessions_repo

router = APIRouter()

_PLACEHOLDER_FPS = 12


def _placeholder_jpeg(message: str) -> bytes:
    """A simple frame shown when no camera is available."""
    try:
        import cv2
        import numpy as np

        img = np.full((360, 640, 3), 18, dtype=np.uint8)
        cv2.putText(img, "CRISP LIVE FEED", (170, 150),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (110, 130, 150), 2, cv2.LINE_AA)
        cv2.putText(img, message, (60, 210),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (90, 110, 130), 1, cv2.LINE_AA)
        ok, buf = cv2.imencode(".jpg", img)
        return buf.tobytes() if ok else b""
    except Exception:
        return b""


def _frame_generator():
    try:
        import cv2
    except Exception:
        cv2 = None
    boundary = b"--frame"
    target_interval = 1.0 / settings.STREAM_FPS
    jpeg_params = [int(cv2.IMWRITE_JPEG_QUALITY), settings.JPEG_QUALITY] if cv2 is not None else []
    last_seq = -1
    while True:
        loop_start = time.time()
        seq, frame = runtime.get_render_frame()

        if frame is None or cv2 is None:
            status_msg = {
                state.CONNECTED: "Waiting for frames...",
                state.RECONNECTING: "Reconnecting to feed...",
                state.DISCONNECTED: "No camera source (set CRISP_CAMERA_SOURCE)",
            }.get(runtime.feed_status, "Feed unavailable")
            payload = _placeholder_jpeg(status_msg)
            yield (boundary + b"\r\nContent-Type: image/jpeg\r\n\r\n" + payload + b"\r\n")
            time.sleep(1.0 / _PLACEHOLDER_FPS)
            continue

        # Skip frames we've already sent — avoids re-encoding/re-pushing duplicates.
        if seq == last_seq:
            time.sleep(0.004)
            continue

        # Reuse an encode another viewer already produced for this exact frame.
        payload = runtime.get_encoded(seq)
        if payload is None:
            annotate_frame(frame)  # draws in place on our private copy
            ok, buf = cv2.imencode(".jpg", frame, jpeg_params)
            payload = buf.tobytes() if ok else b""
            runtime.cache_encoded(seq, payload)

        yield (boundary + b"\r\nContent-Type: image/jpeg\r\n\r\n" + payload + b"\r\n")
        last_seq = seq

        # Cap delivery at STREAM_FPS (sleep only the remaining budget).
        elapsed = time.time() - loop_start
        if elapsed < target_interval:
            time.sleep(target_interval - elapsed)


@router.get("/live/stream")
def live_stream(request: Request, user=Depends(deps.require_login)):
    return StreamingResponse(_frame_generator(),
                             media_type="multipart/x-mixed-replace; boundary=frame")


@router.post("/live/surveillance/start")
def start_surveillance(
    request: Request,
    user=Depends(deps.require_permission("live")),
):
    if not runtime.active_session_id or not sessions_repo.is_active(runtime.active_session_id):
        return RedirectResponse(url="/live?error=no_session", status_code=303)
    runtime.set_surveillance(True)
    logs_repo.write("session", "Surveillance started", user_id=user["user_id"],
                    session_id=runtime.active_session_id)
    return RedirectResponse(url="/live", status_code=303)


@router.post("/live/surveillance/stop")
def stop_surveillance(
    request: Request,
    user=Depends(deps.require_permission("live")),
):
    runtime.set_surveillance(False)
    logs_repo.write("session", "Surveillance paused", user_id=user["user_id"],
                    session_id=runtime.active_session_id)
    return RedirectResponse(url="/live", status_code=303)


@router.get("/api/live/status")
def live_status(request: Request, user=Depends(deps.require_login)):
    snap = runtime.snapshot()
    snap["engine"] = engine.status()
    return JSONResponse(snap)
