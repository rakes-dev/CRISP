"""Shared Jinja2 templates configuration.

Injects globals (current user, settings, runtime feed state) and small filters used
across pages so templates stay declarative.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.config import settings
from app.core import deps, rbac
from app.recognition.state import runtime

_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(_TEMPLATE_DIR))


def _fmt_dt(value) -> str:
    if not value:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    text = str(value)
    return text[:16].replace("T", " ")


def _confidence_pct(value) -> str:
    try:
        return f"{float(value) * 100:.1f}%"
    except (TypeError, ValueError):
        return "—"


templates.env.filters["dt"] = _fmt_dt
templates.env.filters["pct"] = _confidence_pct
templates.env.globals["settings"] = settings


def render(request, template_name: str, **context):
    """Render with the standard global context attached."""
    user = deps.current_user(request)
    ctx = {
        "request": request,
        "user": user,
        "feed": runtime.snapshot(),
        "roles": {
            "admin": settings.ROLE_ADMIN,
            "authority": settings.ROLE_AUTHORITY,
            "operator": settings.ROLE_OPERATOR,
        },
        # Per-user permission map — templates gate nav and actions from this.
        "perms": rbac.permissions_for(user["role"]) if user else {},
    }
    ctx.update(context)
    return templates.TemplateResponse(request, template_name, ctx)
