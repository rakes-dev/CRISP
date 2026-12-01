"""Live Surveillance router (Module 3 feed side).

Streams the single BWC-simulated feed with detection overlays, and exposes
surveillance start/stop (gated by an active Monitoring Session) plus a status API the
dashboard polls for feed health and the active session.
"""
from __future__ import annotations

import time
from io import BytesIO
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from PIL import Image
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.core import deps
from app.core.templating import render
from app.recognition import state
from app.recognition.camera import annotate_frame, camera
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
                state.DISCONNECTED: ("Enable your browser webcam" if camera.browser_enabled
                                     else "Camera unavailable"),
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


def _accept_browser_frame(payload: bytes, owner: tuple) -> None:
    import numpy as np

    try:
        with Image.open(BytesIO(payload), formats=["JPEG"]) as image:
            if image.width > 1280 or image.height > 1280:
                raise HTTPException(413, "Camera frame is too large")
            frame = np.asarray(image.convert("RGB"))[:, :, ::-1].copy()
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, "Invalid JPEG frame") from exc
    if not camera.browser_frame(owner, frame):
        raise HTTPException(409, "Another camera is supplying the live feed")


@router.get("/live/browser-camera")
def browser_camera_window(request: Request, user=Depends(deps.require_permission("live"))):
    if not camera.browser_enabled:
        raise HTTPException(404, "Browser camera mode is disabled")
    return render(request, "browser_camera.html")


@router.post("/api/live/browser-camera/{capture_id}", status_code=204)
async def browser_camera_frame(
    capture_id: UUID, request: Request, user=Depends(deps.require_permission("live")),
):
    if not camera.browser_enabled:
        raise HTTPException(409, "Browser camera mode is disabled")
    if request.headers.get("content-type") != "image/jpeg":
        raise HTTPException(415, "Expected image/jpeg")
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 512 * 1024:
            raise HTTPException(413, "Camera frame is too large")
        payload.extend(chunk)
    await run_in_threadpool(_accept_browser_frame, bytes(payload), (user["user_id"], capture_id))
    return Response(status_code=204)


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
    source = camera.active_source
    snap = runtime.snapshot()
    snap["camera_source"] = source
    snap["engine"] = engine.status()
    return JSONResponse(snap)
