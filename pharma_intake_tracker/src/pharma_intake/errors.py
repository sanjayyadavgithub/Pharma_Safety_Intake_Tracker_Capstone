"""Typed errors and context-sensitive validation messages.

Messages name the field and the rule. They never echo the submitted value, so
description text cannot leak into the UI, logs or exceptions.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

M = TypeVar("M", bound=BaseModel)


@dataclass(frozen=True)
class FieldError:
    field: str
    message: str


class PharmaError(Exception):
    """Base class for all domain errors."""


class IntakeValidationError(PharmaError):
    def __init__(self, errors: list[FieldError]) -> None:
        self.errors = list(errors)
        super().__init__("; ".join(e.message for e in self.errors))


class ToolValidationError(IntakeValidationError):
    """Structured argument error raised by the tool layer."""


class ReportNotFound(PharmaError):
    def __init__(self, ref_id: str) -> None:
        super().__init__(f"No report found with reference {ref_id}")


class DuplicateSubmission(PharmaError):
    def __init__(self, ref_id: str) -> None:
        self.ref_id = ref_id
        super().__init__(f"An identical report already exists as {ref_id}; nothing was saved")


class ReferenceGenerationError(PharmaError):
    pass


class InvalidTransition(PharmaError):
    def __init__(self, current: str, target: str) -> None:
        super().__init__(
            f"Invalid status transition: {current} -> {target}. Allowed lifecycle is "
            "New -> In Review -> Closed (no skips, no backward moves, nothing leaves Closed)"
        )


class ReportFrozen(PharmaError):
    def __init__(self, ref_id: str) -> None:
        super().__init__(
            f"{ref_id} has a pending closure request; status is frozen until a reviewer decides"
        )


class NoPendingClosure(PharmaError):
    def __init__(self, ref_id: str) -> None:
        super().__init__(f"{ref_id} has no pending closure request")


class ReviewerRequired(PharmaError):
    def __init__(self) -> None:
        super().__init__("Only an actor with the reviewer role can approve or reject a closure")


class SelfApproval(PharmaError):
    def __init__(self) -> None:
        super().__init__("The reviewer must be a different actor than the closure requester")


class ConcurrentModification(PharmaError):
    def __init__(self, ref_id: str) -> None:
        super().__init__(f"{ref_id} was changed by someone else; reload and try again")


class CircuitOpen(PharmaError):
    def __init__(self, tool: str) -> None:
        self.tool = tool
        super().__init__(
            f"Circuit breaker open for {tool}: repeated invalid calls were halted. "
            "A reviewer must reset it"
        )


def _short(field: str) -> str:
    return field if len(field) <= 60 else field[:57] + "..."


def map_validation_error(exc: ValidationError) -> list[FieldError]:
    """Convert pydantic errors to explicit field-named messages (no input echo)."""
    out: list[FieldError] = []
    for err in exc.errors():
        field = _short(".".join(str(p) for p in err["loc"]) or "arguments")
        kind = err["type"]
        ctx = err.get("ctx") or {}
        if kind == "missing":
            msg = f"{field} is required"
        elif kind == "string_too_short":
            msg = f"{field} is required and must not be blank"
        elif kind == "string_too_long":
            msg = f"{field} exceeds the maximum length of {ctx.get('max_length')} characters"
        elif kind == "enum":
            msg = f"{field} must be one of: {ctx.get('expected')}"
        elif kind in {"date_parsing", "date_from_datetime_parsing", "date_type", "date_from_datetime_inexact"}:
            msg = f"{field} must be a valid date in YYYY-MM-DD format"
        elif kind in {"string_type", "string_pattern_mismatch"}:
            msg = f"{field} must be valid text"
        elif kind == "extra_forbidden":
            msg = f"{field} is not an accepted field"
        elif kind == "value_error":
            msg = str(ctx.get("error", f"{field} is invalid"))
        else:
            msg = f"{field} is invalid"
        out.append(FieldError(field, msg))
    return out


def validate_model(model: type[M], data: Mapping[str, Any], *, tool: bool = False) -> M:
    """Validate ``data`` against ``model`` and raise a leak-free, structured error."""
    try:
        return model.model_validate(dict(data))
    except ValidationError as exc:
        errors = map_validation_error(exc)
        raise (ToolValidationError if tool else IntakeValidationError)(errors) from None
