"""Recognition worker — the shared engine loop.

Samples the live feed at the configured FPS (not every frame), runs the validated
engine to detect + embed faces, and matches each face against three target sets that
share one engine:

    Watchlist Identification  -> watchlist embeddings (+ Handled suppression)
    Missing Person Search     -> active search embeddings
    Observation Watchlist     -> active observation embeddings

For each confirmed candidate above threshold it captures a snapshot and raises a
Pending-Review alert through the shared lifecycle. Watchlist alerts pass through the
session suppression check first; the other two workflows have their own lifecycles
and are not suppressed.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

from app.config import settings
from app.recognition import state
from app.recognition.engine import DetectedFace, engine
from app.recognition.matcher import Candidate, Target, best_match
from app.recognition.state import runtime
from app.repositories import (
    alerts as alerts_repo,
    handled as handled_repo,
    logs as logs_repo,
    missing_person as missing_repo,
    observation as observation_repo,
    watchlist as watchlist_repo,
)

# match_type -> (workflow label used in alerts/logs)
WATCHLIST = "Watchlist"
MISSING = "Missing Person"
OBSERVATION = "Observation Watchlist"

_TARGET_TTL_SECONDS = 4.0


class _TargetCache:
    """Caches the three target sets, reloaded periodically (cheap at prototype scale)."""

    def __init__(self) -> None:
        self._loaded_at = 0.0
        self.watchlist: list[Target] = []
        self.missing: list[Target] = []
        self.observation: list[Target] = []

    def get(self) -> tuple[list[Target], list[Target], list[Target]]:
        now = time.time()
        if now - self._loaded_at > _TARGET_TTL_SECONDS:
            self.watchlist = watchlist_repo.load_targets()
            self.missing = missing_repo.load_targets()
            self.observation = observation_repo.load_targets()
            self._loaded_at = now
        return self.watchlist, self.missing, self.observation


class RecognitionWorker:
    def __init__(self) -> None:
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._cache = _TargetCache()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="crisp-recognition", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    # -- main loop -----------------------------------------------------------
    def _run(self) -> None:
        interval = 1.0 / float(settings.PROCESSING_FPS)
        while not self._stop.is_set():
            start = time.time()
            try:
                self._tick()
            except Exception as exc:  # keep the worker alive through transient errors
                logs_repo.write("system", f"recognition worker error: {type(exc).__name__}: {exc}")
            elapsed = time.time() - start
            time.sleep(max(0.0, interval - elapsed))

    def _tick(self) -> None:
        session_id = runtime.active_session_id
        if not runtime.surveillance_active or not session_id:
            runtime.set_detections([])
            return

        frame = runtime.get_frame()
        if frame is None:
            return

        faces = engine.detect_faces(frame)
        runtime.set_detections(faces)
        if not faces:
            return

        watchlist_t, missing_t, observation_t = self._cache.get()
        for face in faces:
            self._process_face(face, frame, session_id, watchlist_t, missing_t, observation_t)

    # -- per-face matching across the shared engine --------------------------
    def _process_face(self, face: DetectedFace, frame: np.ndarray, session_id: int,
                      watchlist_t: list[Target], missing_t: list[Target],
                      observation_t: list[Target]) -> None:
        # Each workflow points the same engine at a different target set.
        wl = best_match(face.embedding, watchlist_t)
        if wl is not None:
            # Watchlist Identification: suppression check before raising an alert.
            if handled_repo.is_handled(session_id, wl.record_id):
                return
            self._raise_alert(WATCHLIST, wl, face, frame, session_id)

        mp = best_match(face.embedding, missing_t)
        if mp is not None:
            self._raise_alert(MISSING, mp, face, frame, session_id)

        ob = best_match(face.embedding, observation_t)
        if ob is not None:
            self._raise_alert(OBSERVATION, ob, face, frame, session_id)

    def _raise_alert(self, match_type: str, candidate: Candidate, face: DetectedFace,
                     frame: np.ndarray, session_id: int) -> None:
        # Debounce so we don't create an alert every sampled frame for the same target.
        if alerts_repo.recently_alerted(match_type, candidate.record_id, session_id,
                                        settings.ALERT_COOLDOWN_SECONDS):
            return

        snapshot_path = self._capture_snapshot(frame, face, match_type)
        from app.repositories import snapshots as snapshots_repo

        snapshot_id = snapshots_repo.create(snapshot_path, match_type) if snapshot_path else None
        reference_image = self._reference_image(match_type, candidate.record_id)

        alert_id = alerts_repo.create(
            match_type=match_type,
            source_record_id=candidate.record_id,
            confidence_score=round(candidate.score, 4),
            reference_image=reference_image,
            snapshot_id=snapshot_id,
            session_id=session_id,
        )
        logs_repo.write(
            event_type="match",
            event_details=f"{match_type} candidate '{candidate.name}' (confidence {candidate.score:.3f})",
            session_id=session_id,
            related_alert_id=alert_id,
        )

    # -- helpers -------------------------------------------------------------
    def _capture_snapshot(self, frame: np.ndarray, face: DetectedFace, match_type: str) -> Optional[str]:
        try:
            import cv2
        except Exception:
            return None
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        safe = match_type.lower().replace(" ", "_")
        filename = f"{safe}_{ts}.jpg"
        path = settings.SNAPSHOT_DIR / filename
        # Save the full frame (evidence) — the match is visible in context.
        cv2.imwrite(str(path), frame)
        return f"snapshots/{filename}"

    def _reference_image(self, match_type: str, record_id: int) -> Optional[str]:
        if match_type == WATCHLIST:
            r = watchlist_repo.get(record_id)
            return r["reference_image_path"] if r else None
        if match_type == MISSING:
            r = missing_repo.get(record_id)
            return r["reference_image_path"] if r else None
        r = observation_repo.get(record_id)
        return r["snapshot_image"] if r else None


worker = RecognitionWorker()
