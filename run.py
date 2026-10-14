"""CRISP Version 1.0 — launcher.

    python run.py

Honours CRISP_HOST / CRISP_PORT (see .env.example). The recognition engine, camera
feed and worker start automatically with the app.
"""
from __future__ import annotations

import uvicorn

from app.config import settings

if __name__ == "__main__":
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=False)
