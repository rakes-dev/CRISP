"""Authentication router — login / logout (Module 1)."""
from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app.core import deps
from app.core.security import verify_password
from app.repositories import logs as logs_repo
from app.repositories import users as users_repo

router = APIRouter()


@router.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    user = users_repo.get_by_username(username.strip())
    if user is None or not user["is_active"] or not verify_password(password, user["password_hash"]):
        return RedirectResponse(url="/login?error=1", status_code=303)
    user = dict(user)
    deps.login_user(request, user)
    logs_repo.write("login", f"{user['name']} ({user['role']}) signed in", user_id=user["user_id"])
    return RedirectResponse(url="/dashboard", status_code=303)


@router.post("/logout")
def logout(request: Request):
    user = deps.current_user(request)
    if user:
        logs_repo.write("logout", f"{user['name']} signed out", user_id=user["user_id"])
    deps.logout_user(request)
    return RedirectResponse(url="/login", status_code=303)
