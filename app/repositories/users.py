"""Users repository — authentication lookups and Admin user management."""
from __future__ import annotations

from typing import Optional

from app.core.security import hash_password
from app.database import db


def get_by_username(username: str):
    return db.query_one("SELECT * FROM users WHERE username = ?", (username,))


def get_by_id(user_id: int):
    return db.query_one("SELECT * FROM users WHERE user_id = ?", (user_id,))


def list_users() -> list:
    return db.query_all("SELECT * FROM users ORDER BY role, name")


def create(name: str, username: str, password: str, role: str) -> int:
    return db.execute(
        """INSERT INTO users (name, username, password_hash, role)
           VALUES (?, ?, ?, ?)""",
        (name, username, hash_password(password), role),
    )


def update(user_id: int, name: str, role: str, is_active: int) -> None:
    db.execute(
        "UPDATE users SET name = ?, role = ?, is_active = ? WHERE user_id = ?",
        (name, role, is_active, user_id),
    )


def set_password(user_id: int, password: str) -> None:
    db.execute(
        "UPDATE users SET password_hash = ? WHERE user_id = ?",
        (hash_password(password), user_id),
    )


def set_active(user_id: int, is_active: int) -> None:
    db.execute("UPDATE users SET is_active = ? WHERE user_id = ?", (is_active, user_id))


def username_exists(username: str, exclude_id: Optional[int] = None) -> bool:
    if exclude_id:
        row = db.query_one(
            "SELECT 1 FROM users WHERE username = ? AND user_id != ?", (username, exclude_id)
        )
    else:
        row = db.query_one("SELECT 1 FROM users WHERE username = ?", (username,))
    return row is not None
