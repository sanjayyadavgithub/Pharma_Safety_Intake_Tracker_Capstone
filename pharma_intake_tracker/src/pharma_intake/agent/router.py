"""Deterministic, rule-based semantic router (step 3). Pure function, no side effects."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from ..rag.text import content_tokens


class Route(str, Enum):
    DIRECT = "direct"
    HYBRID_RAG = "hybrid_rag"
    INTAKE_FORM = "intake_form"
    STATUS_MANAGER = "status_manager"


@dataclass(frozen=True)
class RouteDecision:
    route: Route
    reason: str


TOOL_CALL_RE = re.compile(
    r"^\s*(submit_intake_report|update_status|review_closure)\b\s*(.*)$", re.DOTALL
)
_GREETING = re.compile(
    r"^\s*(hi|hello|hey|greetings|good\s+(morning|afternoon|evening)|thanks|thank\s+you|help)"
    r"[\s!.,?]*(there|team|assistant)?[\s!.,?]*$",
    re.IGNORECASE,
)
_REF = re.compile(r"\bREF-\d{4}-\d{4}\b", re.IGNORECASE)
_STATUS_VERB = re.compile(
    r"\b(move|set|update|change|close|closure|approve|reject|start|review|status|mark|advance)\b",
    re.IGNORECASE,
)
_QUESTION = re.compile(
    r"(\?\s*$|^\s*(what|which|how|where|when|why|who|does|do|is|are|show|find|search|list|tell)\b|\bsop\b)",
    re.IGNORECASE,
)
_INTAKE = re.compile(
    r"\b(new|submit|file|log|create|record|add|raise|enter)\b.{0,30}"
    r"\b(report|complaint|adverse event|intake|case)\b",
    re.IGNORECASE,
)


def route(text: str) -> RouteDecision:
    """Priority: tool call > greeting > status > intake > RAG (any content words) > Direct."""
    call = TOOL_CALL_RE.match(text)
    if call:
        if call.group(1) == "submit_intake_report":
            return RouteDecision(Route.INTAKE_FORM, "explicit submit_intake_report call")
        return RouteDecision(Route.STATUS_MANAGER, f"explicit {call.group(1)} call")
    if _GREETING.match(text):
        return RouteDecision(Route.DIRECT, "greeting")
    if _REF.search(text) and _STATUS_VERB.search(text):
        return RouteDecision(Route.STATUS_MANAGER, "reference id with a triage verb")
    if not _QUESTION.search(text) and _INTAKE.search(text):
        return RouteDecision(Route.INTAKE_FORM, "new submission request")
    if not content_tokens(text):
        return RouteDecision(Route.DIRECT, "fallback")
    if _QUESTION.search(text) or re.search(r"\b(lot|LOT-\d{5}|procedure|history|historical)\b", text, re.I):
        return RouteDecision(Route.HYBRID_RAG, "historical or SOP lookup")
    return RouteDecision(Route.HYBRID_RAG, "keyword lookup")
