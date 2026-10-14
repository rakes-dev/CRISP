"""Live feed acquisition — the BWC-simulated smartphone feed.

A single active feed (by design). A background thread reads frames continuously and
publishes the latest one; feed health (Connected / Reconnecting / Disconnected) is
tracked with automatic reconnection — streaming reliability is the top demo-day risk.
"""
from __future__ import annotations

import threading
import time
from typing import Optional

import numpy as np

from app.config import settings
from app.recognition import state
from app.recognition.state import runtime


class CameraStream:
    def __init__(self, source=None) -> None:
        self.source = settings.CAMERA_SOURCE if source is None else source
        self._cap = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    # -- lifecycle -----------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="crisp-camera", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            if self._cap is not None:
                self._cap.release()
                self._cap = None
        runtime.set_feed_status(state.DISCONNECTED)
        runtime.set_frame(None)

    # -- internals -----------------------------------------------------------
    def _open(self) -> bool:
        try:
            import cv2  # local import so the app boots without OpenCV present
        except Exception:
            runtime.set_feed_status(state.DISCONNECTED)
            return False

        source = self.source
        backends = []
        if isinstance(source, (int, str)) and str(source).isdigit():
            index = int(source)
            backends.append((index, None))
            if hasattr(cv2, "CAP_DSHOW"):
                backends.append((index, cv2.CAP_DSHOW))
        else:
            backends.append((source, None))
            # If the configured stream is unavailable, fall back to the local webcam.
            backends.append((0, None))
            if hasattr(cv2, "CAP_DSHOW"):
                backends.append((0, cv2.CAP_DSHOW))

        for src, backend in backends:
            try:
                cap = cv2.VideoCapture(src, backend) if backend is not None else cv2.VideoCapture(src)
            except Exception:
                continue
            if cap.isOpened():
                with self._lock:
                    self._cap = cap
                    # Keep the internal capture buffer tiny so read() returns the freshest frame
                    # instead of draining a backlog of stale frames — the main source of the
                    # "delayed movement / high latency" seen with network (IP-camera) streams.
                    try:
                        self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    except Exception:
                        pass
                return True

        return False

    def _run(self) -> None:
        runtime.set_feed_status(state.RECONNECTING)
        if not self._open():
            runtime.set_feed_status(state.DISCONNECTED)
        backoff = 1.0
        while not self._stop.is_set():
            cap = self._cap
            if cap is None or not cap.isOpened():
                runtime.set_feed_status(state.RECONNECTING)
                time.sleep(backoff)
                if self._open():
                    backoff = 1.0
                else:
                    backoff = min(backoff * 1.5, 5.0)
                continue
            ok, frame = cap.read()
            if not ok or frame is None:
                runtime.set_feed_status(state.RECONNECTING)
                with self._lock:
                    if self._cap is not None:
                        self._cap.release()
                        self._cap = None
                time.sleep(0.3)
                continue
            runtime.set_feed_status(state.CONNECTED)
            runtime.set_frame(frame)
            # No fixed sleep here: cap.read() blocks at the stream's native rate, which
            # paces the loop and keeps the (size-1) capture buffer drained. A fixed delay
            # would let frames accumulate and reintroduce latency.
        runtime.set_feed_status(state.DISCONNECTED)


def annotate_frame(frame: np.ndarray) -> np.ndarray:
    """Draw current detection boxes onto the frame in place, and return it.

    The caller owns a fresh copy (from RuntimeState.get_render_frame), so drawing in
    place avoids a second full-frame copy per streamed frame.
    """
    try:
        import cv2
    except Exception:
        return frame
    for face in runtime.latest_detections:
        x1, y1, x2, y2 = face.bbox
        cv2.rectangle(frame, (x1, y1), (x2, y2), (180, 220, 60), 2)
        label = f"{face.det_score:.2f}"
        cv2.putText(frame, label, (x1, max(0, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180, 220, 60), 1, cv2.LINE_AA)
    return frame


camera = CameraStream()
