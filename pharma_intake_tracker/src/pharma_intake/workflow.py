"""Status lifecycle: New -> In Review -> Closed, with a HITL gate on closure."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from . import audit, config, repository
from .errors import (
    InvalidTransition,
    NoPendingClosure,
    ReportFrozen,
    ReviewerRequired,
    SelfApproval,
)
from .schemas import Actor, Decision, Role, Status

ALLOWED: dict[Status, Status] = {
    Status.NEW: Status.IN_REVIEW,
    Status.IN_REVIEW: Status.CLOSED,
}
CHANGED = "CHANGED"


@dataclass(frozen=True)
class TransitionResult:
    ref_id: str
    status: Status  # current status after the call (frozen while closure is pending)
    outcome: str  # CHANGED | PENDING_HUMAN_APPROVAL


def request_transition(
    conn: sqlite3.Connection, ref_id: str, target: Status, actor: Actor
) -> TransitionResult:
    report = repository.get_report(conn, ref_id)
    current = Status(report["status"])
    if repository.get_pending_closure(conn, ref_id):
        raise ReportFrozen(ref_id)
    if ALLOWED.get(current) is not target:
        raise InvalidTransition(current.value, target.value)
    if target is Status.CLOSED:
        with conn:
            repository.add_closure_request(conn, ref_id, actor)
            audit.record(
                conn, "CLOSURE_REQUESTED", actor, ref_id, current.value, current.value
            )
        return TransitionResult(ref_id, current, config.PENDING_HUMAN_APPROVAL)
    with conn:
        repository.set_status(conn, ref_id, current, target)
        audit.record(conn, "STATUS_CHANGED", actor, ref_id, current.value, target.value)
    return TransitionResult(ref_id, target, CHANGED)


def review_closure(
    conn: sqlite3.Connection, ref_id: str, decision: Decision, reviewer: Actor
) -> TransitionResult:
    repository.get_report(conn, ref_id)
    pending = repository.get_pending_closure(conn, ref_id)
    if pending is None:
        raise NoPendingClosure(ref_id)
    if reviewer.role is not Role.REVIEWER:
        raise ReviewerRequired()
    if reviewer.actor_id == pending["requested_by"]:
        raise SelfApproval()
    with conn:
        if decision is Decision.APPROVE:
            repository.decide_closure(conn, pending["id"], "approved", reviewer)
            repository.set_status(conn, ref_id, Status.IN_REVIEW, Status.CLOSED)
            audit.record(
                conn, "CLOSURE_APPROVED", reviewer, ref_id, Status.IN_REVIEW.value, Status.CLOSED.value
            )
            return TransitionResult(ref_id, Status.CLOSED, CHANGED)
        repository.decide_closure(conn, pending["id"], "rejected", reviewer)
        audit.record(
            conn, "CLOSURE_REJECTED", reviewer, ref_id, Status.IN_REVIEW.value, Status.IN_REVIEW.value
        )
    return TransitionResult(ref_id, Status.IN_REVIEW, CHANGED)
