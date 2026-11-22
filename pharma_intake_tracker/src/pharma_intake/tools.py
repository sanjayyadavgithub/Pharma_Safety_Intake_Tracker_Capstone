"""Typed tools (step 1). Every call is validated, auto-repaired or rejected, then executed.

The UI and the assistant both go through ``ToolBox``; neither touches SQL.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import sqlite3
from collections.abc import Mapping
from enum import Enum
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field

from . import audit, config, repository, workflow
from .agent.breaker import CircuitBreaker
from .errors import (
    CircuitOpen,
    FieldError,
    IntakeValidationError,
    PharmaError,
    ToolValidationError,
    validate_model,
)
from .schemas import (
    Actor,
    Category,
    Decision,
    IntakeReport,
    ReporterType,
    ReviewClosureArgs,
    Status,
    UpdateStatusArgs,
)

KEY_ALIASES = {
    "lot": "batch_id",
    "lot_number": "batch_id",
    "lot_no": "batch_id",
    "batch": "batch_id",
    "batch_number": "batch_id",
    "batch_no": "batch_id",
    "product": "product_name",
    "received_date": "date_received",
    "reporter": "reporter_type",
    "type": "category",
    "report_category": "category",
    "onset_date": "event_onset_date",
    "ref": "ref_id",
    "reference": "ref_id",
    "reference_id": "ref_id",
    "status": "to_status",
    "new_status": "to_status",
    "target_status": "to_status",
    "action": "decision",
}
CATEGORY_SHORTHAND = {"ae": Category.AE.value, "pqc": Category.PQC.value}
_LOT_LOOSE = re.compile(r"^\s*lot[-_\s]?(\d{5})\s*$", re.IGNORECASE | re.ASCII)

ENUM_FIELDS: dict[str, type[Enum]] = {
    "category": Category,
    "reporter_type": ReporterType,
    "to_status": Status,
    "decision": Decision,
}


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str
    ok: bool
    code: str  # OK | PENDING_HUMAN_APPROVAL | VALIDATION_ERROR | DOMAIN_ERROR | CIRCUIT_TRIPPED | CIRCUIT_OPEN
    message: str
    data: dict[str, Any] = Field(default_factory=dict)
    repairs: list[str] = Field(default_factory=list)
    errors: list[dict[str, str]] = Field(default_factory=list)


def _signature(raw: Any) -> str:
    """Hash of the canonical arguments (a hash, so no text is retained in memory)."""
    try:
        canon = json.dumps(raw, sort_keys=True, default=str)
    except (TypeError, ValueError):
        canon = repr(type(raw))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _match_enum(value: str, enum_cls: type[Enum]) -> Optional[str]:
    folded = " ".join(value.split()).casefold()
    if enum_cls is Category and folded in CATEGORY_SHORTHAND:
        return CATEGORY_SHORTHAND[folded]
    for member in enum_cls:
        if str(member.value).casefold() == folded:
            return str(member.value)
    return None


def _repair_value(field: str, value: Any) -> tuple[Any, Optional[str]]:
    if not isinstance(value, str):
        return value, None
    if field == "batch_id":
        m = _LOT_LOOSE.match(value)
        if m and value != f"LOT-{m.group(1)}":
            return f"LOT-{m.group(1)}", f"batch_id normalised to LOT-{m.group(1)}"
    elif field == "ref_id":
        fixed = value.strip().upper()
        if fixed != value:
            return fixed, "ref_id normalised to upper case"
    elif field in ENUM_FIELDS:
        matched = _match_enum(value, ENUM_FIELDS[field])
        if matched is not None and matched != value:
            return matched, f"{field} normalised to '{matched}'"
    return value, None


def repair_args(raw: Mapping[str, Any], fields: set[str]) -> tuple[dict[str, Any], list[str]]:
    """Auto-repair obvious typos (key aliases, case, spacing, lot format); report every repair."""
    out: dict[str, Any] = {}
    repairs: list[str] = []
    for key, value in raw.items():
        key = str(key)
        norm = re.sub(r"[\s\-]+", "_", key.strip().lower())
        target = key
        if norm in fields:
            target = norm
        elif KEY_ALIASES.get(norm) in fields:
            target = KEY_ALIASES[norm]
        else:
            close = difflib.get_close_matches(norm, sorted(fields), n=1, cutoff=0.8)
            if close:
                target = close[0]
        if target != key:
            if target in out or target in raw:
                target = key  # ambiguous: leave unrepaired so validation reports it
            else:
                repairs.append(f"renamed field '{key[:40]}' to '{target}'")
        value, note = _repair_value(target, value)
        if note:
            repairs.append(note)
        out[target] = value
    return out, repairs


class ToolBox:
    """Validated tool calls for one synthetic actor, guarded by a circuit breaker."""

    def __init__(
        self, conn: sqlite3.Connection, actor: Actor, breaker: Optional[CircuitBreaker] = None
    ) -> None:
        self.conn = conn
        self.actor = actor
        self.breaker = breaker or CircuitBreaker()

    # -- public tools -----------------------------------------------------
    def submit_intake_report(self, args: Any) -> ToolResult:
        return self._invoke(
            "submit_intake_report", args, set(IntakeReport.model_fields), IntakeReport, self._submit
        )

    def update_status(self, args: Any) -> ToolResult:
        return self._invoke(
            "update_status", args, set(UpdateStatusArgs.model_fields), UpdateStatusArgs, self._update
        )

    def review_closure(self, args: Any) -> ToolResult:
        return self._invoke(
            "review_closure", args, set(ReviewClosureArgs.model_fields), ReviewClosureArgs, self._review
        )

    # -- read helpers for the UI (no SQL in app.py) ------------------------
    def list_reports(
        self, status: Optional[str] = None, category: Optional[str] = None, search: Optional[str] = None
    ) -> list[dict]:
        return repository.list_reports(self.conn, status, category, search)

    def list_pending_closures(self) -> list[dict]:
        return repository.list_pending_closures(self.conn)

    def get_audit(self, ref_id: Optional[str] = None) -> list[dict]:
        return audit.list_audit(self.conn, ref_id)

    def reset_breaker(self) -> None:
        if self.actor.role.value != "reviewer":
            raise PharmaError("Only a reviewer can reset the circuit breaker")
        self.breaker.reset()

    # -- internals --------------------------------------------------------
    def _invoke(
        self,
        tool: str,
        raw: Any,
        fields: set[str],
        model: type[BaseModel],
        execute: Callable[[Any, list[str]], ToolResult],
    ) -> ToolResult:
        try:
            self.breaker.check(tool)
        except CircuitOpen as exc:
            with self.conn:
                audit.record(self.conn, "CIRCUIT_BLOCKED", self.actor)
            return ToolResult(tool=tool, ok=False, code="CIRCUIT_OPEN", message=str(exc))

        signature = _signature(raw)
        try:
            if not isinstance(raw, Mapping):
                raise ToolValidationError(
                    [FieldError("arguments", "arguments must be a JSON object of named fields")]
                )
            repaired, repairs = repair_args(raw, fields)
            parsed = validate_model(model, repaired, tool=True)
        except IntakeValidationError as exc:
            tripped = self.breaker.record_failure(tool, signature)
            if tripped:
                with self.conn:
                    audit.record(self.conn, "CIRCUIT_TRIPPED", self.actor)
            return ToolResult(
                tool=tool,
                ok=False,
                code="CIRCUIT_TRIPPED" if tripped else "VALIDATION_ERROR",
                message=(
                    f"Execution halted: the same invalid {tool} call was repeated "
                    f"{self.breaker.max_consecutive + 1} times. {exc}"
                    if tripped
                    else str(exc)
                ),
                errors=[{"field": e.field, "message": e.message} for e in exc.errors],
            )
        self.breaker.record_success(tool)
        try:
            return execute(parsed, repairs)
        except PharmaError as exc:
            return ToolResult(
                tool=tool, ok=False, code="DOMAIN_ERROR", message=str(exc), repairs=repairs
            )
        except sqlite3.Error:
            # Never surface driver internals (they can echo SQL or values) to the UI.
            return ToolResult(
                tool=tool,
                ok=False,
                code="DOMAIN_ERROR",
                message="A storage error occurred; nothing was saved. Please retry.",
                repairs=repairs,
            )

    def _submit(self, report: IntakeReport, repairs: list[str]) -> ToolResult:
        ref = repository.create_report(self.conn, report, self.actor)
        return ToolResult(
            tool="submit_intake_report",
            ok=True,
            code="OK",
            message=f"Report saved as {ref}",
            data={"ref_id": ref, "status": Status.NEW.value},
            repairs=repairs,
        )

    def _update(self, args: UpdateStatusArgs, repairs: list[str]) -> ToolResult:
        res = workflow.request_transition(self.conn, args.ref_id, args.to_status, self.actor)
        pending = res.outcome == config.PENDING_HUMAN_APPROVAL
        return ToolResult(
            tool="update_status",
            ok=True,
            code=res.outcome if pending else "OK",
            message=(
                f"{res.ref_id} closure requested; status stays {res.status.value} until a "
                "different reviewer approves"
                if pending
                else f"{res.ref_id} is now {res.status.value}"
            ),
            data={"ref_id": res.ref_id, "status": res.status.value},
            repairs=repairs,
        )

    def _review(self, args: ReviewClosureArgs, repairs: list[str]) -> ToolResult:
        res = workflow.review_closure(self.conn, args.ref_id, args.decision, self.actor)
        return ToolResult(
            tool="review_closure",
            ok=True,
            code="OK",
            message=f"{res.ref_id} closure {args.decision.value}d; status is {res.status.value}"
            if args.decision is Decision.APPROVE
            else f"{res.ref_id} closure rejected; status stays {res.status.value}",
            data={"ref_id": res.ref_id, "status": res.status.value},
            repairs=repairs,
        )
