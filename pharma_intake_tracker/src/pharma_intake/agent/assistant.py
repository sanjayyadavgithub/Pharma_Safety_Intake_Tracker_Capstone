"""Control plane entry point: guardrail -> router -> tool / RAG -> trace.

Order is fixed: the guardrail and the router always run before any tool or RAG call.
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .. import config
from ..rag.pipeline import HybridRAG, RAGResult
from ..tools import ToolBox, ToolResult
from . import guardrails, router
from .memory import ShortTermMemory
from .router import Route

_REF = re.compile(r"\bREF-\d{4}-\d{4}\b", re.IGNORECASE)
_CALL_ARGS = re.compile(r"^\s*(\{.*\})\s*$", re.DOTALL)

HELP_TEXT = (
    "Hello. I can look up SOPs and past reports (ask a question), route a status update "
    "(e.g. 'move REF-2026-0001 to In Review'), or take a new report via the Intake tab "
    "(or: submit_intake_report {json}). I never assess causality, treatment or reportability."
)
INTAKE_HINT = (
    "To submit a new report use the Intake tab, or send: "
    'submit_intake_report {"category": "...", "product_name": "...", "batch_id": "LOT-12345", '
    '"date_received": "YYYY-MM-DD", "reporter_type": "...", "description": "..."}'
)


@dataclass
class AssistantReply:
    route: Optional[Route]
    text: str
    refused: bool = False
    tool_result: Optional[ToolResult] = None
    rag: Optional[RAGResult] = None
    llm_routed: bool = False


@dataclass
class Assistant:
    conn: sqlite3.Connection
    tools: ToolBox
    memory: ShortTermMemory = field(default_factory=ShortTermMemory)
    rag_factory: Optional[Callable[[sqlite3.Connection], HybridRAG]] = None
    groq_token: Optional[str] = None
    groq_model: Optional[str] = None

    def handle(self, text: str) -> AssistantReply:
        refusal = guardrails.check(text)
        if refusal.refused:
            self.memory.add(f"guardrail:{refusal.category}", "refuse", "fixed refusal returned")
            return AssistantReply(None, refusal.message, refused=True)

        llm_routed = False
        if self.groq_token and self.groq_model:
            try:
                from ..llm.llm_router import llm_route
                decision = llm_route(text, self.groq_token, self.groq_model)
                llm_routed = True
            except Exception:
                decision = router.route(text)
        else:
            decision = router.route(text)
        thought = f"route={decision.route.value} ({decision.reason})"

        if decision.route is Route.DIRECT:
            reply = AssistantReply(decision.route, HELP_TEXT, llm_routed=llm_routed)
            self.memory.add(thought, "direct_response", "help text")
        elif decision.route is Route.INTAKE_FORM:
            reply = self._intake(text, thought)
            reply.llm_routed = llm_routed
        elif decision.route is Route.STATUS_MANAGER:
            reply = self._status(text, thought)
            reply.llm_routed = llm_routed
        else:
            reply = self._rag(text, thought)
            reply.llm_routed = llm_routed
        return reply

    # -- routes -----------------------------------------------------------
    def _parse_call(self, text: str) -> tuple[Optional[str], Any]:
        m = router.TOOL_CALL_RE.match(text)
        if not m:
            return None, None
        body = _CALL_ARGS.match(m.group(2))
        if not body:
            return m.group(1), m.group(2)  # not a JSON object -> invalid args (counts for breaker)
        try:
            return m.group(1), json.loads(body.group(1))
        except ValueError:
            return m.group(1), m.group(2)

    def _intake(self, text: str, thought: str) -> AssistantReply:
        name, args = self._parse_call(text)
        if name != "submit_intake_report":
            self.memory.add(thought, "intake_hint", "no tool call made")
            return AssistantReply(Route.INTAKE_FORM, INTAKE_HINT)
        result = self.tools.submit_intake_report(args)
        self.memory.add(thought, "submit_intake_report", f"{result.code}: {result.message}")
        return AssistantReply(Route.INTAKE_FORM, result.message, tool_result=result)

    def _status(self, text: str, thought: str) -> AssistantReply:
        name, args = self._parse_call(text)
        if name is None:
            ref = _REF.search(text)
            lowered = text.lower()
            ref_id = ref.group(0).upper() if ref else ""
            if re.search(r"\b(approve|approved)\b", lowered):
                name, args = "review_closure", {"ref_id": ref_id, "decision": "approve"}
            elif re.search(r"\breject", lowered):
                name, args = "review_closure", {"ref_id": ref_id, "decision": "reject"}
            elif re.search(r"\bclos", lowered):
                name, args = "update_status", {"ref_id": ref_id, "to_status": "Closed"}
            elif re.search(r"in review|start review|review", lowered):
                name, args = "update_status", {"ref_id": ref_id, "to_status": "In Review"}
            else:
                self.memory.add(thought, "status_hint", "target status not understood")
                return AssistantReply(
                    Route.STATUS_MANAGER,
                    "Say the target, e.g. 'move REF-2026-0001 to In Review' or 'close REF-2026-0001'.",
                )
        tool = getattr(self.tools, name)
        result = tool(args)
        self.memory.add(thought, name, f"{result.code}: {result.message}")
        return AssistantReply(Route.STATUS_MANAGER, result.message, tool_result=result)

    def _rag(self, text: str, thought: str) -> AssistantReply:
        factory = self.rag_factory or (lambda conn: HybridRAG.from_db(conn))
        result = factory(self.conn).query(text)
        self.memory.add(
            thought,
            "hybrid_rag",
            f"{len(result.citations)} source(s)" if result.found else config.NO_SOURCES_MESSAGE,
        )
        return AssistantReply(Route.HYBRID_RAG, result.answer, rag=result)
