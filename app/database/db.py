"""SQLite connection and query helpers.

A deliberately thin data layer (stdlib sqlite3) — transparent and dependency-free,
appropriate for a prototype. Connections are short-lived per call; WAL mode plus a
write lock keep the background recognition worker and the web requests safe.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterable, Iterator, Optional

from app.config import settings

_write_lock = threading.Lock()
_initialised = False


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(
        settings.DB_PATH,
        timeout=30.0,
        check_same_thread=False,
        detect_types=sqlite3.PARSE_DECLTYPES,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = _connect()
    try:
        yield conn
    finally:
        conn.close()


def query_all(sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(sql, tuple(params)).fetchall()


def query_one(sql: str, params: Iterable[Any] = ()) -> Optional[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(sql, tuple(params)).fetchone()


def execute(sql: str, params: Iterable[Any] = ()) -> int:
    """Run an INSERT/UPDATE/DELETE; returns lastrowid (for inserts)."""
    with _write_lock, get_conn() as conn:
        cur = conn.execute(sql, tuple(params))
        conn.commit()
        return cur.lastrowid


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """A single atomic unit of work for multi-statement operations.

    Foreign-key enforcement stays ON for the whole transaction. The body either
    completes and COMMITs, or any exception triggers a full ROLLBACK and re-raise —
    nothing is partially applied. The global write lock is held throughout so the
    background recognition worker cannot interleave writes mid-operation.
    """
    with _write_lock:
        conn = _connect()
        conn.isolation_level = None  # take manual control of the transaction
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


def execute_script(sql_script: str) -> None:
    with _write_lock, get_conn() as conn:
        conn.executescript(sql_script)
        conn.commit()


def init_db() -> None:
    """Create tables from schema.sql (idempotent)."""
    global _initialised
    if _initialised:
        return
    schema_path = settings.DB_PATH.parent / "app" / "database" / "schema.sql"
    if not schema_path.exists():
        # resolve relative to this module
        from pathlib import Path

        schema_path = Path(__file__).resolve().parent / "schema.sql"
    execute_script(schema_path.read_text(encoding="utf-8"))
    _initialised = True
