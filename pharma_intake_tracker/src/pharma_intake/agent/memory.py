"""Dual memory (step 2): volatile ReAct trace + SQLite-backed long-term state."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from .. import audit, repository

MAX_STEPS = 100


@dataclass(frozen=True)
class Step:
    thought: str
    action: str
    observation: str


@dataclass
class ShortTermMemory:
    """Thought-Action-Observation trace. Lives in process memory only."""

    steps: list[Step] = field(default_factory=list)

    def add(self, thought: str, action: str, observation: str) -> None:
        self.steps.append(Step(thought, action, observation))
        del self.steps[:-MAX_STEPS]

    def clear(self) -> None:
        self.steps.clear()

    def render(self) -> list[str]:
        return [
            f"Thought: {s.thought} | Action: {s.action} | Observation: {s.observation}"
            for s in self.steps
        ]


class LongTermMemory:
    """Report state, status transitions and audit history, persisted in SQLite."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def report_state(self, ref_id: str) -> dict:
        return repository.get_report(self._conn, ref_id)

    def transition_log(self, ref_id: str) -> list[dict]:
        return [
            r
            for r in audit.list_audit(self._conn, ref_id)
            if r["action"] in {"STATUS_CHANGED", "CLOSURE_APPROVED", "CLOSURE_REJECTED", "CLOSURE_REQUESTED"}
        ]

    def audit_history(self, ref_id: str | None = None) -> list[dict]:
        return audit.list_audit(self._conn, ref_id)
