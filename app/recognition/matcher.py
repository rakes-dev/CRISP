"""Matching utilities: cosine similarity, target-set search, embedding (de)serialise.

Pure NumPy — no InsightFace dependency, so it is trivially testable and reused by
every workflow against its own target set. Linear comparison is intentional at
prototype scale (FAISS deferred, per the baseline).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Optional

import numpy as np

from app.config import settings


# -- serialisation -----------------------------------------------------------
def embedding_to_json(embedding: np.ndarray) -> str:
    return json.dumps([round(float(x), 7) for x in np.asarray(embedding).ravel()])


def embedding_from_json(blob: Optional[str]) -> Optional[np.ndarray]:
    if not blob:
        return None
    try:
        arr = np.asarray(json.loads(blob), dtype=np.float32)
        return arr if arr.size else None
    except (json.JSONDecodeError, TypeError, ValueError):
        return None


# -- similarity --------------------------------------------------------------
def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    a = np.asarray(a, dtype=np.float32).ravel()
    b = np.asarray(b, dtype=np.float32).ravel()
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) + 1e-8
    return float(np.dot(a, b) / denom)


@dataclass
class Target:
    """A single entry in a workflow's active target set."""
    record_id: int
    embedding: np.ndarray
    name: str = ""


@dataclass
class Candidate:
    record_id: int
    name: str
    score: float


def best_match(
    probe: np.ndarray,
    targets: list[Target],
    threshold: Optional[float] = None,
) -> Optional[Candidate]:
    """Highest-scoring target above threshold, or None.

    The score is cosine similarity from the engine; it is CRISP's "confidence score"
    surfaced in the verification popup, alerts and logs.
    """
    if not targets:
        return None
    thr = settings.SIMILARITY_THRESHOLD if threshold is None else threshold
    best: Optional[Candidate] = None
    for t in targets:
        score = cosine_similarity(probe, t.embedding)
        if score >= thr and (best is None or score > best.score):
            best = Candidate(record_id=t.record_id, name=t.name, score=score)
    return best
