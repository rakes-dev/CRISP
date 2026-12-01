"""Live feed acquisition — the BWC-simulated smartphone feed.

A single active feed (by design). A background thread reads frames continuously and
publishes the latest one; feed health (Connected / Reconnecting / Disconnected) is
tracked with automatic reconnection — streaming reliability is the top demo-day risk.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import numpy as np

from app.config import settings
from app.recognition import state
from app.recognition.state import runtime


class CameraStream:
    def __init__(self, source=None, ip_url=None) -> None:
        self.source = settings.CAMERA_SOURCE if source is None else source
        self.ip_url = settings.CAMERA_IP_URL if ip_url is None else ip_url
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._active_source = None
        self._browser_owner = None
        self._browser_deadline = 0.0

    @property
    def browser_enabled(self) -> bool:
        return self.source in ("auto", "browser")

    @property
    def active_source(self) -> str | None:
        with self._lock:
            self._expire_browser()
            return self._active_source

    def browser_frame(self, owner: tuple, frame: np.ndarray) -> bool:
        with self._lock:
            now = time.monotonic()
            if self._stop.is_set() or not self.browser_enabled:
                return False
            if self._active_source in ("device", "ip"):
                return False
            if self._browser_owner != owner and now < self._browser_deadline:
                return False
            self._browser_owner = owner
            self._browser_deadline = now + 3
            self._publish("browser", frame)
            return True

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="crisp-camera", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            self._clear(state.DISCONNECTED)

    def _publish(self, source: str, frame: np.ndarray) -> None:
        if self._active_source != source:
            runtime.set_detections([])
        self._active_source = source
        runtime.set_frame(frame)
        runtime.set_feed_status(state.CONNECTED)

    def _clear(self, status: str) -> None:
        self._active_source = None
        self._browser_owner = None
        self._browser_deadline = 0
        runtime.set_frame(None)
        runtime.set_detections([])
        runtime.set_feed_status(status)

    def _expire_browser(self) -> None:
        if self._browser_owner is not None and time.monotonic() >= self._browser_deadline:
            self._clear(state.DISCONNECTED)

    def _sources(self):
        if self.source == "browser":
            return
        if self.source != "auto":
            yield ("device" if isinstance(self.source, int) else "ip"), self.source
            return
        if sys.platform == "linux":
            for device in sorted(Path("/dev").glob("video[0-9]*")):
                if device.name[5:].isdigit():
                    yield "device", int(device.name[5:])
        else:
            yield "device", 0
        if self.ip_url:
            yield "ip", self.ip_url

    def _capture(self, cv2, source: str, address, backend=None) -> None:
        if isinstance(address, int) and sys.platform == "linux":
            if not Path(f"/dev/video{address}").exists():
                return
        cap = cv2.VideoCapture()
        try:
            if isinstance(address, str) and address.startswith(("http://", "https://", "rtsp://")):
                cap.open(address, cv2.CAP_FFMPEG, [
                    cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                    cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
                ])
            elif backend is not None:
                cap.open(address, backend)
            else:
                cap.open(address)
            if not cap.isOpened():
                return
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok or frame is None or not frame.size:
                    break
                with self._lock:
                    if self._stop.is_set():
                        break
                    self._browser_owner = None
                    self._browser_deadline = 0
                    self._publish(source, frame)
        except cv2.error:
            pass
        finally:
            cap.release()
            with self._lock:
                if self._active_source == source:
                    self._clear(state.RECONNECTING)

    def _run(self) -> None:
        try:
            import cv2
        except ImportError:
            cv2 = None
        while not self._stop.is_set():
            if cv2 is not None:
                for source, address in self._sources():
                    if self._stop.is_set():
                        return
                    self._capture(cv2, source, address)
                    if source == "device" and sys.platform == "win32" and not self._stop.is_set():
                        self._capture(cv2, source, address, cv2.CAP_DSHOW)
            with self._lock:
                if self._stop.is_set():
                    return
                self._expire_browser()
                if self._active_source is None:
                    runtime.set_feed_status(state.DISCONNECTED)
            # Recheck devices even while the browser is supplying frames.
            if self._stop.wait(0.5 if self.source == "browser" else 2):
                return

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
