"""Append-only audit trail. Whitelisted columns only; never description text."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Optional

from . import config
from .schemas import Actor

COLUMNS = ("id", "ts", "action", "ref_id", "actor_id", "actor_role", "from_status", "to_status")


def record(
    conn: sqlite3.Connection,
    action: str,
    actor: Actor,
    ref_id: Optional[str] = None,
    from_status: Optional[str] = None,
    to_status: Optional[str] = None,
) -> None:
    """Insert one audit row. Call inside the caller's transaction."""
    if action not in config.AUDIT_ACTIONS:
        raise ValueError(f"Unknown audit action: {action}")
    conn.execute(
        "INSERT INTO audit (ts, action, ref_id, actor_id, actor_role, from_status, to_status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            action,
            ref_id,
            actor.actor_id,
            actor.role.value,
            from_status,
            to_status,
        ),
    )


def list_audit(
    conn: sqlite3.Connection, ref_id: Optional[str] = None, limit: int = 500
) -> list[dict]:
    sql = "SELECT id, ts, action, ref_id, actor_id, actor_role, from_status, to_status FROM audit"
    params: list = []
    if ref_id:
        sql += " WHERE ref_id = ?"
        params.append(ref_id)
    sql += " ORDER BY id LIMIT ?"
    params.append(limit)
    return [dict(r) for r in conn.execute(sql, params)]
