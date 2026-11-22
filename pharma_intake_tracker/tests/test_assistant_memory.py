import json

import pytest

from pharma_intake import config, db
from pharma_intake.agent import router
from pharma_intake.agent.assistant import Assistant
from pharma_intake.agent.memory import LongTermMemory, ShortTermMemory
from pharma_intake.agent.router import Route
from pharma_intake.rag.pipeline import HybridRAG
from pharma_intake.schemas import Actor, Role
from pharma_intake.tools import ToolBox


@pytest.fixture
def assistant(conn, tools):
    return Assistant(conn, tools)


def test_refusal_happens_before_any_tool_or_rag_call(conn, op, monkeypatch):
    calls = []

    class SpyTools:
        def __getattr__(self, name):
            calls.append(name)
            raise AssertionError("tool must not be called")

    def rag_factory(_conn):
        calls.append("rag")
        raise AssertionError("RAG must not be called")

    a = Assistant(conn, SpyTools(), rag_factory=rag_factory)
    monkeypatch.setattr(router, "route", lambda t: calls.append("router"))
    for text in ("Did the drug cause this?", "Recommend treatment", "Is it reportable?"):
        reply = a.handle(text)
        assert reply.refused and reply.text == config.REFUSAL_MESSAGE and reply.route is None
    assert calls == []


def test_router_runs_before_tools(conn, op, payload, monkeypatch):
    order = []
    real_route = router.route
    monkeypatch.setattr(router, "route", lambda t: (order.append("route"), real_route(t))[1])
    tools = ToolBox(conn, op)
    real_submit = tools.submit_intake_report
    monkeypatch.setattr(tools, "submit_intake_report", lambda a: (order.append("tool"), real_submit(a))[1])
    Assistant(conn, tools).handle("submit_intake_report " + json.dumps(payload()))
    assert order == ["route", "tool"]


def test_greeting_is_direct(assistant):
    reply = assistant.handle("hello")
    assert reply.route is Route.DIRECT and "never assess causality" in reply.text


def test_intake_route_without_payload_gives_hint(assistant, conn):
    reply = assistant.handle("I want to log a new complaint")
    assert reply.route is Route.INTAKE_FORM and "Intake tab" in reply.text and reply.tool_result is None


def test_intake_via_tool_call_json(assistant, conn, payload):
    reply = assistant.handle("submit_intake_report " + json.dumps(payload()))
    assert reply.tool_result.ok and reply.text.startswith("Report saved as REF-")


def test_natural_language_status_flow(conn, op, reviewer, payload):
    operator = ToolBox(conn, op)
    ref = operator.submit_intake_report(payload()).data["ref_id"]
    a = Assistant(conn, operator)
    assert "In Review" in a.handle(f"move {ref} to In Review").text
    pending = a.handle(f"close {ref}")
    assert pending.tool_result.code == config.PENDING_HUMAN_APPROVAL
    reviewer_assistant = Assistant(conn, ToolBox(conn, reviewer))
    assert "Closed" in reviewer_assistant.handle(f"approve {ref}").text


def test_status_request_without_target(assistant):
    reply = assistant.handle("update the status of REF-2026-0001")
    assert reply.route is Route.STATUS_MANAGER and "Say the target" in reply.text


def test_breaker_via_assistant_three_identical_invalid_calls(assistant, conn):
    text = 'submit_intake_report {"batch_id": "LOT-1"}'
    codes = [assistant.handle(text).tool_result.code for _ in range(3)]
    assert codes == ["VALIDATION_ERROR", "VALIDATION_ERROR", "CIRCUIT_TRIPPED"]
    assert assistant.handle(text).tool_result.code == "CIRCUIT_OPEN"


def test_invalid_json_counts_as_invalid_arguments(assistant):
    text = "submit_intake_report {not json"
    assert assistant.handle(text).tool_result.code == "VALIDATION_ERROR"


def test_rag_route_returns_citations(conn, op, payload):
    a = Assistant(conn, ToolBox(conn, op))
    reply = a.handle("What does the SOP say about lot LOT-88392?")
    assert reply.route is Route.HYBRID_RAG and reply.rag.found
    assert 1 <= len(reply.rag.citations) <= 5


# --- step 2: dual memory ----------------------------------------------------------------------
def test_react_trace_order_and_volatility(conn, op):
    memory = ShortTermMemory()
    a = Assistant(conn, ToolBox(conn, op), memory)
    a.handle("hello")
    a.handle("Did the drug cause this?")
    a.handle("What does the SOP say about LOT-88392?")
    rendered = memory.render()
    assert len(rendered) == 3
    assert all(line.index("Thought:") < line.index("Action:") < line.index("Observation:") for line in rendered)
    assert "direct_response" in rendered[0] and "refuse" in rendered[1] and "hybrid_rag" in rendered[2]
    fresh = Assistant(conn, ToolBox(conn, op))  # a new session starts empty
    assert fresh.memory.steps == []
    memory.clear()
    assert memory.steps == []


def test_trace_is_capped():
    memory = ShortTermMemory()
    for i in range(250):
        memory.add("t", "a", str(i))
    assert len(memory.steps) == 100 and memory.steps[-1].observation == "249"


def test_trace_never_contains_description(conn, op, payload):
    memory = ShortTermMemory()
    a = Assistant(conn, ToolBox(conn, op), memory)
    a.handle("submit_intake_report " + json.dumps(payload(description="TRACE-SECRET-MARKER")))
    assert "TRACE-SECRET-MARKER" not in " ".join(memory.render())


def test_long_term_memory_survives_reopen(tmp_path, op, reviewer, payload):
    path = tmp_path / "ltm.db"
    first = db.connect(path)
    operator = ToolBox(first, op)
    ref = operator.submit_intake_report(payload()).data["ref_id"]
    operator.update_status({"ref_id": ref, "to_status": "In Review"})
    operator.update_status({"ref_id": ref, "to_status": "Closed"})
    first.close()

    second = db.connect(path)
    ltm = LongTermMemory(second)
    assert ltm.report_state(ref)["status"] == "In Review"
    assert [r["action"] for r in ltm.transition_log(ref)] == ["STATUS_CHANGED", "CLOSURE_REQUESTED"]
    assert ltm.audit_history(ref)[0]["action"] == "REPORT_CREATED"
    second.close()
