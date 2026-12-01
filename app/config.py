"""Central configuration for CRISP.

All tunables (threshold, frame-sampling rate, camera source, paths) are read from
the environment with prototype-safe defaults, per the roadmap's "configuration
management" requirement. Nothing here mandates a stack beyond the frozen baseline.
"""
from __future__ import annotations

import os
from pathlib import Path


def _read_env_file(path: Path) -> None:
    """Minimal .env loader (no external dependency)."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


BASE_DIR = Path(__file__).resolve().parent.parent
_read_env_file(BASE_DIR / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


class Settings:
    # Paths
    BASE_DIR: Path = BASE_DIR

    # Server
    HOST: str = os.environ.get("CRISP_HOST", "127.0.0.1")
    PORT: int = _int("CRISP_PORT", 8000)
    SECRET_KEY: str = os.environ.get("CRISP_SECRET_KEY", "crisp-dev-secret-change-me")

    # Storage
    DB_PATH: Path = BASE_DIR / os.environ.get("CRISP_DB_PATH", "crisp.db")
    MEDIA_DIR: Path = BASE_DIR / os.environ.get("CRISP_MEDIA_DIR", "media")
    REFERENCE_DIR: Path = MEDIA_DIR / "reference"
    SNAPSHOT_DIR: Path = MEDIA_DIR / "snapshots"

    # Recognition engine (validated buffalo_l subsystem)
    SIMILARITY_THRESHOLD: float = _float("CRISP_SIMILARITY_THRESHOLD", 0.60)
    ONNX_PROVIDERS: list[str] = [
        p.strip() for p in os.environ.get("CRISP_ONNX_PROVIDERS", "CPUExecutionProvider").split(",") if p.strip()
    ]
    DET_SIZE: int = _int("CRISP_DET_SIZE", 640)
    MIN_FACE_SIZE: int = _int("CRISP_MIN_FACE_SIZE", 40)

    # Live feed
    # Camera source is an int (webcam index) when purely numeric, else a stream URL.
    _raw_camera: str = os.environ.get("CRISP_CAMERA_SOURCE", "auto").strip() or "auto"
    CAMERA_SOURCE = int(_raw_camera) if _raw_camera.isdigit() else _raw_camera
    CAMERA_IP_URL: str = os.environ.get("CRISP_CAMERA_IP_URL", "").strip()
    PROCESSING_FPS: int = max(1, _int("CRISP_PROCESSING_FPS", 4))
    # Browser MJPEG delivery ceiling and JPEG quality for the display path. These affect
    # only how the annotated feed is streamed to the browser — never recognition inputs.
    STREAM_FPS: int = max(1, _int("CRISP_STREAM_FPS", 25))
    JPEG_QUALITY: int = min(100, max(30, _int("CRISP_JPEG_QUALITY", 80)))

    # Alerts
    ALERT_COOLDOWN_SECONDS: int = _int("CRISP_ALERT_COOLDOWN_SECONDS", 20)

    # Roles
    ROLE_ADMIN: str = "Admin"
    ROLE_AUTHORITY: str = "Authority"
    ROLE_OPERATOR: str = "Staff"  # "Staff / Operator"
    ALL_ROLES: tuple[str, ...] = (ROLE_ADMIN, ROLE_AUTHORITY, ROLE_OPERATOR)

    def ensure_dirs(self) -> None:
        self.MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        self.REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
        self.SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()
