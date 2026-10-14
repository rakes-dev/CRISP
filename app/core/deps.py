"""Authentication & RBAC dependencies.

Session-cookie auth (Starlette SessionMiddleware). `current_user` reads the session;
`require_login` / `require_roles` are FastAPI dependencies that enforce access. A 401
from a browser navigation is converted to a redirect to /login by an exception handler
in main.py.
"""
from __future__ import annotations

from typing import Callable, Optional

from fastapi import HTTPException, Request, status

from app.core import rbac
from app.repositories import users as users_repo


def current_user(request: Request) -> Optional[dict]:
    uid = request.session.get("user_id")
    if not uid:
        return None
    row = users_repo.get_by_id(uid)
    if row is None or not row["is_active"]:
        return None
    return dict(row)


def login_user(request: Request, user: dict) -> None:
    request.session["user_id"] = user["user_id"]
    request.session["role"] = user["role"]
    request.session["name"] = user["name"]


def logout_user(request: Request) -> None:
    request.session.clear()


def require_login(request: Request) -> dict:
    user = current_user(request)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Login required")
    return user


def require_roles(*roles: str) -> Callable[[Request], dict]:
    def dependency(request: Request) -> dict:
        user = require_login(request)
        if user["role"] not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
        return user

    return dependency


def require_permission(permission: str) -> Callable[[Request], dict]:
    """Server-side guard driven by the central RBAC model.

    Enforces authorization for every protected route, so privilege escalation via
    direct URL access or crafted HTTP requests is blocked regardless of the UI.
    """
    def dependency(request: Request) -> dict:
        user = require_login(request)
        if not rbac.can(user["role"], permission):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
        return user

    return dependency
