"""Admin User Management router (Module 1 / v1.1) — Admin role only."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from app.config import settings
from app.core import deps
from app.repositories import logs as logs_repo
from app.repositories import users as users_repo

router = APIRouter()
_ADMIN = deps.require_permission("users_manage")


@router.post("/users/create")
def create_user(
    request: Request,
    name: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    role: str = Form(...),
    user=Depends(_ADMIN),
):
    username = username.strip()
    if role not in settings.ALL_ROLES or users_repo.username_exists(username):
        return RedirectResponse(url="/users?error=invalid", status_code=303)
    uid = users_repo.create(name.strip(), username, password, role)
    logs_repo.write("user_mgmt", f"Created user '{username}' ({role})", user_id=user["user_id"])
    return RedirectResponse(url="/users", status_code=303)


@router.post("/users/{user_id}/update")
def update_user(
    request: Request,
    user_id: int,
    name: str = Form(...),
    role: str = Form(...),
    is_active: str = Form("1"),
    user=Depends(_ADMIN),
):
    if role not in settings.ALL_ROLES:
        return RedirectResponse(url="/users?error=invalid", status_code=303)
    users_repo.update(user_id, name.strip(), role, 1 if is_active == "1" else 0)
    logs_repo.write("user_mgmt", f"Updated user #{user_id}", user_id=user["user_id"])
    return RedirectResponse(url="/users", status_code=303)


@router.post("/users/{user_id}/password")
def reset_password(
    request: Request,
    user_id: int,
    password: str = Form(...),
    user=Depends(_ADMIN),
):
    if password:
        users_repo.set_password(user_id, password)
        logs_repo.write("user_mgmt", f"Reset password for user #{user_id}", user_id=user["user_id"])
    return RedirectResponse(url="/users", status_code=303)
