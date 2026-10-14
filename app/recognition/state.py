"""Shared runtime state for the live surveillance subsystem.

Holds the single active feed's latest annotated frame, current detections, feed
health, the active monitoring session, and the surveillance on/off flag. Kept in
memory because it is ephemeral operational state (a single BWC feed by design).
"""
from __future__ import annotations

import threading
from typing import Optional

import numpy as np

from app.recognition.engine import DetectedFace

# Feed health states (v1.1)
CONNECTED = "Connected"
RECONNECTING = "Reconnecting"
DISCONNECTED = "Disconnected"


class RuntimeState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.active_session_id: Optional[int] = None
        self.surveillance_active: bool = False
        self.feed_status: str = DISCONNECTED
        self._latest_frame: Optional[np.ndarray] = None
        self.latest_detections: list[DetectedFace] = []
        # Display pipeline: a monotonically increasing frame id and a one-slot cache of
        # the encoded JPEG for the current frame. This lets multiple stream viewers
        # (e.g. Live + Observation) share a single encode instead of each re-encoding.
        self._frame_seq: int = 0
        self._encoded: Optional[tuple[int, bytes]] = None

    # -- session / surveillance ---------------------------------------------
    def set_active_session(self, session_id: Optional[int]) -> None:
        with self._lock:
            self.active_session_id = session_id
            if session_id is None:
                self.surveillance_active = False

    def set_surveillance(self, active: bool) -> None:
        with self._lock:
            self.surveillance_active = active

    # -- frame ---------------------------------------------------------------
    def set_frame(self, frame: Optional[np.ndarray]) -> None:
        with self._lock:
            self._latest_frame = frame
            self._frame_seq += 1          # a fresh frame arrived
            self._encoded = None          # invalidate the stale encode

    def get_frame(self) -> Optional[np.ndarray]:
        with self._lock:
            return None if self._latest_frame is None else self._latest_frame.copy()

    def get_render_frame(self) -> tuple[int, Optional[np.ndarray]]:
        """Return (frame_seq, frame_copy) for the display path, or (seq, None)."""
        with self._lock:
            seq = self._frame_seq
            frame = None if self._latest_frame is None else self._latest_frame.copy()
        return seq, frame

    def get_encoded(self, seq: int) -> Optional[bytes]:
        """Return the cached JPEG for this frame id, if another viewer already made it."""
        with self._lock:
            if self._encoded is not None and self._encoded[0] == seq:
                return self._encoded[1]
        return None

    def cache_encoded(self, seq: int, data: bytes) -> None:
        with self._lock:
            if seq == self._frame_seq:   # only cache if still the current frame
                self._encoded = (seq, data)

    def set_detections(self, detections: list[DetectedFace]) -> None:
        with self._lock:
            self.latest_detections = detections

    # -- feed health ---------------------------------------------------------
    def set_feed_status(self, status: str) -> None:
        with self._lock:
            self.feed_status = status

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "active_session_id": self.active_session_id,
                "surveillance_active": self.surveillance_active,
                "feed_status": self.feed_status,
                "face_count": len(self.latest_detections),
            }


runtime = RuntimeState()
