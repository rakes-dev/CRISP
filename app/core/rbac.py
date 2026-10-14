"""Central RBAC model — the single source of truth for CRISP authorization.

Role hierarchy (a total order): Admin ⊇ Authority ⊇ Operator. Each permission declares
the *minimum* role that grants it; higher roles inherit automatically via rank
comparison. Every page gate, route guard and template check derives from this one map,
so authorization stays consistent across the whole application and cannot drift.

"Roles & Permissions" administration is exercised through User Management (an Admin
assigns each user's role), so it shares the `users_manage` permission — there is no
separate module to add.
"""
from __future__ import annotations

from app.config import settings

# Higher number = more privilege. Inheritance rule: role_rank >= required_rank.
ROLE_RANK = {
    settings.ROLE_OPERATOR: 1,
    settings.ROLE_AUTHORITY: 2,
    settings.ROLE_ADMIN: 3,
}

# permission -> minimum role that is allowed to use it
_MIN_ROLE = {
    "dashboard":        settings.ROLE_OPERATOR,
    "live":             settings.ROLE_OPERATOR,   # view live feed + control surveillance
    "alerts":           settings.ROLE_OPERATOR,   # alert review + lifecycle actions
    "missing_person":   settings.ROLE_OPERATOR,
    "observation":      settings.ROLE_OPERATOR,
    "watchlist_view":   settings.ROLE_OPERATOR,   # view watchlist records
    "watchlist_manage": settings.ROLE_AUTHORITY,  # register / edit / delete records
    "session_view":     settings.ROLE_OPERATOR,   # view monitoring sessions
    "session_start":    settings.ROLE_OPERATOR,   # begin / resume a session for surveillance
    "session_end":      settings.ROLE_AUTHORITY,  # ending a session is a supervisory action
    "reports":          settings.ROLE_AUTHORITY,  # operational review
    "logs":             settings.ROLE_AUTHORITY,  # logs & audit
    "users_manage":     settings.ROLE_ADMIN,      # user management / roles & permissions
}

PERMISSIONS = tuple(_MIN_ROLE.keys())


def role_rank(role: str) -> int:
    return ROLE_RANK.get(role, 0)


def can(role: str, permission: str) -> bool:
    """True if `role` meets or exceeds the minimum role for `permission`."""
    required = _MIN_ROLE.get(permission)
    if required is None:
        return False
    return role_rank(role) >= role_rank(required)


def permissions_for(role: str) -> dict:
    """Boolean map of every permission for a role — used to gate the UI declaratively."""
    return {perm: can(role, perm) for perm in _MIN_ROLE}
