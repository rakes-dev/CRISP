"""CRISP Version 1.0 — application entrypoint.

Single-process FastAPI app. Wires session auth, static/media mounts, the live
surveillance subsystem (camera + recognition worker, started on app startup), and all
feature routers. Server-rendered Jinja pages keep the prototype simple to run and demo.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.database import db
from app.database.seed import seed
from app.recognition.camera import camera
from app.recognition.worker import worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    db.init_db()
    seed()  # idempotent: seeds only if the DB is empty
    camera.start()
    worker.start()
    yield
    # Shutdown
    worker.stop()
    camera.stop()


app = FastAPI(title="CRISP — Crowd Recognition & Intelligent Surveillance Platform",
              version="1.0", lifespan=lifespan)

app.add_middleware(SessionMiddleware, secret_key=settings.SECRET_KEY, max_age=60 * 60 * 8)

# Static assets and stored media (reference images + match snapshots)
app.mount("/static", StaticFiles(directory=str(settings.BASE_DIR / "app" / "static")), name="static")
app.mount("/media", StaticFiles(directory=str(settings.MEDIA_DIR)), name="media")


# -- auth-aware error handling ----------------------------------------------
@app.exception_handler(HTTPException)
async def auth_exception_handler(request: Request, exc: HTTPException):
    is_api = request.url.path.startswith("/api")
    if exc.status_code == 401 and not is_api:
        return RedirectResponse(url="/login", status_code=303)
    if exc.status_code == 403 and not is_api:
        return RedirectResponse(url="/dashboard?error=forbidden", status_code=303)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


# -- routers -----------------------------------------------------------------
from app.routers import auth, pages  # noqa: E402

app.include_router(pages.router)
app.include_router(auth.router)

# Feature routers are registered here as each module is built:
from app.routers import (  # noqa: E402
    admin_users, alerts, live, logs as logs_router,
    missing_person, observation, sessions, watchlist,
)

app.include_router(sessions.router)
app.include_router(watchlist.router)
app.include_router(live.router)
app.include_router(alerts.router)
app.include_router(missing_person.router)
app.include_router(observation.router)
app.include_router(admin_users.router)
app.include_router(logs_router.router)
