"""Recognition engine — wrapper around the validated buffalo_l subsystem (v1.3).

This is the single integration point for the AI dependency. Application code calls
this interface only; it never imports InsightFace directly. That realises the
"One Recognition Engine -> Multiple Operational Workflows" principle and keeps a
future model swap cheap.

The validated pipeline (Python 3.11 / OpenCV / ONNX Runtime / InsightFace buffalo_l)
performs: detection -> alignment -> 512-dim embedding -> age/gender -> cosine
verification. Age/gender are produced by the model but are treated as passive
metadata only and drive no feature (kept within the v1.0 out-of-scope boundary).

The engine loads lazily and degrades gracefully: if the dependency is not installed,
`is_available()` returns False and the rest of CRISP (auth, watchlist CRUD, sessions,
logs) still runs for demonstration.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from app.config import settings


@dataclass
class DetectedFace:
    """One detected face in a frame."""
    bbox: tuple[int, int, int, int]          # x1, y1, x2, y2
    embedding: np.ndarray                    # 512-dim, L2-normalised
    det_score: float                         # detector confidence
    age: Optional[int] = None                # passive metadata only
    gender: Optional[str] = None             # passive metadata only

    @property
    def width(self) -> int:
        return self.bbox[2] - self.bbox[0]

    @property
    def height(self) -> int:
        return self.bbox[3] - self.bbox[1]


class RecognitionEngine:
    """Thread-safe lazy wrapper around InsightFace FaceAnalysis (buffalo_l)."""

    def __init__(self) -> None:
        self._app = None
        self._lock = threading.Lock()
        self._load_error: Optional[str] = None
        self._loaded = False

    # -- lifecycle -----------------------------------------------------------
    def _ensure_loaded(self) -> bool:
        if self._loaded:
            return self._app is not None
        with self._lock:
            if self._loaded:
                return self._app is not None
            try:
                from insightface.app import FaceAnalysis  # type: ignore

                app = FaceAnalysis(name="buffalo_l", providers=settings.ONNX_PROVIDERS)
                app.prepare(ctx_id=0, det_size=(settings.DET_SIZE, settings.DET_SIZE))
                self._app = app
            except Exception as exc:  # pragma: no cover - environment dependent
                self._load_error = f"{type(exc).__name__}: {exc}"
                self._app = None
            finally:
                self._loaded = True
        return self._app is not None

    def is_available(self) -> bool:
        return self._ensure_loaded()

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def status(self) -> dict:
        available = self._ensure_loaded()
        return {
            "available": available,
            "model": "buffalo_l",
            "threshold": settings.SIMILARITY_THRESHOLD,
            "providers": settings.ONNX_PROVIDERS,
            "error": self._load_error,
        }

    # -- core operations -----------------------------------------------------
    def detect_faces(self, frame_bgr: np.ndarray) -> list[DetectedFace]:
        """Detect + embed every face in a BGR frame. Returns [] if unavailable."""
        if not self._ensure_loaded():
            return []
        faces = self._app.get(frame_bgr)
        results: list[DetectedFace] = []
        for f in faces:
            x1, y1, x2, y2 = (int(v) for v in f.bbox)
            if min(x2 - x1, y2 - y1) < settings.MIN_FACE_SIZE:
                continue  # image-quality gate before recognition
            emb = getattr(f, "normed_embedding", None)
            if emb is None:
                emb = f.embedding / (np.linalg.norm(f.embedding) + 1e-8)
            gender = None
            if getattr(f, "gender", None) is not None:
                gender = "M" if int(f.gender) == 1 else "F"
            results.append(
                DetectedFace(
                    bbox=(x1, y1, x2, y2),
                    embedding=np.asarray(emb, dtype=np.float32),
                    det_score=float(getattr(f, "det_score", 0.0)),
                    age=int(f.age) if getattr(f, "age", None) is not None else None,
                    gender=gender,
                )
            )
        return results

    def embed_primary_face(self, image_bgr: np.ndarray) -> Optional[np.ndarray]:
        """Embedding of the largest face in an enrollment image, or None."""
        faces = self.detect_faces(image_bgr)
        if not faces:
            return None
        largest = max(faces, key=lambda fc: fc.width * fc.height)
        return largest.embedding


# Module-level singleton — the shared engine.
engine = RecognitionEngine()
