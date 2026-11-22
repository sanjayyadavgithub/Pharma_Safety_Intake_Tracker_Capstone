"""SQLite connection and schema. The audit table is append-only (triggers)."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Union

from . import config


def _in(values: tuple[str, ...]) -> str:
    return ", ".join("'" + v + "'" for v in values)  # constants from config, never user input


SCHEMA = f"""
CREATE TABLE IF NOT EXISTS reports (
    ref_id            TEXT PRIMARY KEY
        CHECK (ref_id GLOB 'REF-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]'),
    category          TEXT NOT NULL CHECK (category IN ({_in(config.CATEGORIES)})),
    product_name      TEXT NOT NULL,
    batch_id          TEXT NOT NULL,
    date_received     TEXT NOT NULL,
    reporter_type     TEXT NOT NULL CHECK (reporter_type IN ({_in(config.REPORTER_TYPES)})),
    description       TEXT NOT NULL,
    event_description TEXT,
    event_onset_date  TEXT,
    status            TEXT NOT NULL DEFAULT 'New' CHECK (status IN ({_in(config.STATUSES)})),
    fingerprint       TEXT NOT NULL UNIQUE,
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS closure_requests (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ref_id       TEXT NOT NULL REFERENCES reports(ref_id),
    requested_by TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    state        TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'approved', 'rejected')),
    decided_by   TEXT,
    decided_at   TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_closure
    ON closure_requests(ref_id) WHERE state = 'pending';

CREATE TABLE IF NOT EXISTS audit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    action      TEXT NOT NULL CHECK (action IN ({_in(config.AUDIT_ACTIONS)})),
    ref_id      TEXT REFERENCES reports(ref_id),
    actor_id    TEXT NOT NULL,
    actor_role  TEXT NOT NULL CHECK (actor_role IN ({_in(config.ROLES)})),
    from_status TEXT,
    to_status   TEXT
);

CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""


def connect(path: Union[str, Path, None] = None) -> sqlite3.Connection:
    """Open (and initialise) the tracker database. ``:memory:`` is allowed."""
    target = str(path) if path is not None else str(config.db_path())
    if target != ":memory:":
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn
