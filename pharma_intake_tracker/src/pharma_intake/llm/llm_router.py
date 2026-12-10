"""LLM-based intent classifier using Groq function calling. Falls back to deterministic router."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..agent.router import RouteDecision

_CLASSIFY_TOOL = {
    "type": "function",
    "function": {
        "name": "classify_intent",
        "description": "Classify the user message into one allowed intent route.",
        "parameters": {
            "type": "object",
            "properties": {
                "route": {
                    "type": "string",
                    "enum": ["hybrid_rag", "intake_form", "status_manager", "direct"],
                    "description": (
                        "hybrid_rag: SOP lookups, historical queries, batch/lot searches. "
                        "intake_form: submitting a new adverse event or quality complaint. "
                        "status_manager: changing status (New→In Review→Closed), approve/reject. "
                        "direct: greetings, help requests, unclear intent."
                    ),
                },
                "reason": {
                    "type": "string",
                    "description": "One-sentence reason for the classification.",
                },
            },
            "required": ["route", "reason"],
        },
    },
}

_ROUTER_SYSTEM = (
    "You are an intent classifier for a pharmaceutical safety intake system. "
    "Classify the user message into exactly one intent route using the classify_intent tool.\n"
    "Routes:\n"
    "  hybrid_rag     - SOP lookups, historical queries, batch/lot searches\n"
    "  intake_form    - submitting a new adverse event or quality complaint\n"
    "  status_manager - changing status (New->In Review->Closed), approve/reject closures\n"
    "  direct         - greetings, help requests, unclear intent\n"
    "Never assess clinical causality or recommend treatment."
)


def llm_route(text: str, groq_token: str, model: str) -> "RouteDecision":
    """Classify intent via Groq function calling. Raises RuntimeError on any failure."""
    from ..agent.router import Route, RouteDecision

    try:
        import groq as _groq
    except ImportError as exc:
        raise RuntimeError("groq SDK not installed") from exc

    client = _groq.Groq(api_key=groq_token)
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _ROUTER_SYSTEM},
            {"role": "user", "content": text},
        ],
        tools=[_CLASSIFY_TOOL],
        tool_choice={"type": "function", "function": {"name": "classify_intent"}},
        max_tokens=64,
        temperature=0.0,
    )

    tool_call = resp.choices[0].message.tool_calls
    if not tool_call:
        raise RuntimeError("no tool call returned")

    args = json.loads(tool_call[0].function.arguments)
    route = Route(args["route"])
    return RouteDecision(route, f"[llm] {args.get('reason', '')}")
