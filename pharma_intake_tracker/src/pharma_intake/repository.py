"""Persistence for reports and closure requests. Parameterized SQL only."""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from typing import Callable, Optional, Union

from . import audit, config, refgen
from .errors import (
    ConcurrentModification,
    DuplicateSubmission,
    ReferenceGenerationError,
    ReportNotFound,
)
from .schemas import Actor, Category, IntakeReport, Status

_SELECT_REPORT = (
    "SELECT ref_id, category, product_name, batch_id, date_received, reporter_type, description, "
    "event_description, event_onset_date, status, created_at FROM reports"
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def fingerprint(report: IntakeReport) -> str:
    """Content hash used to stop double submits (stores a hash, not the text)."""
    parts = [
        report.category.value,
        report.product_name.casefold(),
        report.batch_id,
        report.date_received.isoformat(),
        report.reporter_type.value,
        report.description,
        report.event_description or "",
        report.event_onset_date.isoformat() if report.event_onset_date else "",
    ]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def create_report(
    conn: sqlite3.Connection,
    report: IntakeReport,
    actor: Actor,
    ref_factory: Callable[[], str] = refgen.new_ref,
) -> str:
    """Save a report and its audit row in ONE transaction; retry on REF collision."""
    fp = fingerprint(report)
    existing = conn.execute("SELECT ref_id FROM reports WHERE fingerprint = ?", (fp,)).fetchone()
    if existing:
        raise DuplicateSubmission(existing["ref_id"])
    for _ in range(config.MAX_REF_ATTEMPTS):
        ref = ref_factory()
        try:
            with conn:
                conn.execute(
                    "INSERT INTO reports (ref_id, category, product_name, batch_id, date_received, "
                    "reporter_type, description, event_description, event_onset_date, status, "
                    "fingerprint, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'New', ?, ?)",
                    (
                        ref,
                        report.category.value,
                        report.product_name,
                        report.batch_id,
                        report.date_received.isoformat(),
                        report.reporter_type.value,
                        report.description,
                        report.event_description,
                        report.event_onset_date.isoformat() if report.event_onset_date else None,
                        fp,
                        _now(),
                    ),
                )
                audit.record(conn, "REPORT_CREATED", actor, ref, None, Status.NEW.value)
            return ref
        except sqlite3.IntegrityError as exc:
            msg = str(exc)
            if "reports.ref_id" in msg:
                continue
            if "reports.fingerprint" in msg:
                row = conn.execute(
                    "SELECT ref_id FROM reports WHERE fingerprint = ?", (fp,)
                ).fetchone()
                raise DuplicateSubmission(row["ref_id"] if row else "an existing reference") from None
            raise
    raise ReferenceGenerationError(
        f"Could not generate a unique reference after {config.MAX_REF_ATTEMPTS} attempts"
    )


def get_report(conn: sqlite3.Connection, ref_id: str) -> dict:
    row = conn.execute(_SELECT_REPORT + " WHERE ref_id = ?", (ref_id,)).fetchone()
    if row is None:
        raise ReportNotFound(ref_id)
    return dict(row)


def list_reports(
    conn: sqlite3.Connection,
    status: Union[Status, str, None] = None,
    category: Union[Category, str, None] = None,
    search: Optional[str] = None,
) -> list[dict]:
    """Saved entries, optionally filtered by status, category and reference search."""
    clauses: list[str] = []
    params: list[str] = []
    if status:
        clauses.append("status = ?")
        params.append(Status(status).value)
    if category:
        clauses.append("category = ?")
        params.append(Category(category).value)
    if search and search.strip():
        clauses.append("instr(upper(ref_id), ?) > 0")
        params.append(search.strip().upper())
    sql = _SELECT_REPORT
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY created_at DESC, ref_id"
    return [dict(r) for r in conn.execute(sql, params)]


def set_status(conn: sqlite3.Connection, ref_id: str, expected: Status, new: Status) -> None:
    """Optimistic update: only succeeds if the status is still ``expected``."""
    cur = conn.execute(
        "UPDATE reports SET status = ? WHERE ref_id = ? AND status = ?",
        (new.value, ref_id, expected.value),
    )
    if cur.rowcount != 1:
        raise ConcurrentModification(ref_id)


# --- Closure requests (HITL) ---------------------------------------------
def add_closure_request(conn: sqlite3.Connection, ref_id: str, actor: Actor) -> None:
    conn.execute(
        "INSERT INTO closure_requests (ref_id, requested_by, requested_at) VALUES (?, ?, ?)",
        (ref_id, actor.actor_id, _now()),
    )


def get_pending_closure(conn: sqlite3.Connection, ref_id: str) -> Optional[dict]:
    row = conn.execute(
        "SELECT id, ref_id, requested_by, requested_at, state FROM closure_requests "
        "WHERE ref_id = ? AND state = 'pending'",
        (ref_id,),
    ).fetchone()
    return dict(row) if row else None


def list_pending_closures(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT id, ref_id, requested_by, requested_at, state FROM closure_requests "
        "WHERE state = 'pending' ORDER BY id"
    )
    return [dict(r) for r in rows]


def decide_closure(conn: sqlite3.Connection, closure_id: int, state: str, actor: Actor) -> None:
    cur = conn.execute(
        "UPDATE closure_requests SET state = ?, decided_by = ?, decided_at = ? "
        "WHERE id = ? AND state = 'pending'",
        (state, actor.actor_id, _now(), closure_id),
    )
    if cur.rowcount != 1:
        raise ConcurrentModification(f"closure request {closure_id}")
