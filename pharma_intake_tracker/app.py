"""Streamlit UI: Intake | Dashboard | Assistant | Audit. No SQL here; all calls go through tools."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

import streamlit as st  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from pharma_intake import config, db  # noqa: E402
from pharma_intake.agent.assistant import Assistant  # noqa: E402
from pharma_intake.agent.breaker import CircuitBreaker  # noqa: E402
from pharma_intake.agent.memory import ShortTermMemory  # noqa: E402
from pharma_intake.errors import PharmaError  # noqa: E402
from pharma_intake.rag.dense import load_embedder  # noqa: E402
from pharma_intake.rag.pipeline import HybridRAG  # noqa: E402
from pharma_intake.rag.rerank import load_reranker  # noqa: E402
from pharma_intake.schemas import Actor, Category  # noqa: E402
from pharma_intake.tools import ToolBox  # noqa: E402

st.set_page_config(page_title="Pharma Safety Intake Tracker", layout="wide")
st.title("Pharma Safety Intake & Triage Tracker")
st.warning(config.DISCLAIMER)

if "conn" not in st.session_state:
    st.session_state.conn = db.connect()
    st.session_state.breaker = CircuitBreaker()
    st.session_state.memory = ShortTermMemory()
    embedder, warn_e = load_embedder()
    reranker, warn_r = load_reranker()
    st.session_state.models = (embedder, reranker)
    st.session_state.model_warnings = [w for w in (warn_e, warn_r) if w]
conn = st.session_state.conn

with st.sidebar:
    st.header("Synthetic operator")
    actor_id = st.text_input("Operator id", value="op-001")
    role = st.selectbox("Role", list(config.ROLES))
    for w in st.session_state.model_warnings:
        st.caption(f"Warning: {w}")
try:
    actor = Actor(actor_id=actor_id.strip(), role=role)
except ValidationError:
    st.error("Operator id must be synthetic, like 'op-001' (letters, dash, 3 digits).")
    st.stop()
tools = ToolBox(conn, actor, st.session_state.breaker)

tab_intake, tab_dash, tab_assist, tab_audit = st.tabs(["Intake", "Dashboard", "Assistant", "Audit"])

with tab_intake:
    st.subheader("New report")
    st.caption("Do not enter patient names, ages, dates of birth or contact details.")
    category = st.selectbox("Report category", list(config.CATEGORIES), key="category")
    with st.form("intake_form", clear_on_submit=False):
        product_name = st.text_input("Product name")
        batch_id = st.text_input("Batch / lot number (LOT-NNNNN)")
        date_received = st.date_input("Date received", value=date.today())
        reporter_type = st.selectbox("Reporter type", list(config.REPORTER_TYPES))
        description = st.text_area("Description")
        event_description = event_onset = ""
        if category == Category.AE.value:
            event_description = st.text_area("Event description")
            event_onset = st.text_input("Event onset date (YYYY-MM-DD)")
        submitted = st.form_submit_button("Submit report")
    if submitted:
        payload = {
            "category": category,
            "product_name": product_name,
            "batch_id": batch_id,
            "date_received": date_received.isoformat(),
            "reporter_type": reporter_type,
            "description": description,
        }
        if category == Category.AE.value:
            payload["event_description"] = event_description
            payload["event_onset_date"] = event_onset
        result = tools.submit_intake_report(payload)
        if result.ok:
            st.success(result.message)
        else:
            st.error("Report not saved:")
            for err in result.errors or [{"message": result.message}]:
                st.write(f"- {err['message']}")

with tab_dash:
    st.subheader("Tracker")
    c1, c2, c3 = st.columns(3)
    status_filter = c1.selectbox("Status", ["All", *config.STATUSES])
    type_filter = c2.selectbox("Report type", ["All", *config.CATEGORIES])
    search = c3.text_input("Search reference")
    rows = tools.list_reports(
        None if status_filter == "All" else status_filter,
        None if type_filter == "All" else type_filter,
        search or None,
    )
    if rows:
        shown = [{k: v for k, v in r.items() if k != "description"} for r in rows]
        st.dataframe(shown, use_container_width=True)
    else:
        st.info("No reports match the selected filters.")

    st.subheader("Status actions")
    refs = [r["ref_id"] for r in tools.list_reports()]
    if refs:
        ref = st.selectbox("Report", refs)
        a, b = st.columns(2)
        if a.button("Start review (New -> In Review)"):
            res = tools.update_status({"ref_id": ref, "to_status": "In Review"})
            (st.success if res.ok else st.error)(res.message)
        if b.button("Request closure (In Review -> Closed)"):
            res = tools.update_status({"ref_id": ref, "to_status": "Closed"})
            (st.warning if res.code == config.PENDING_HUMAN_APPROVAL else st.error)(res.message)
    st.subheader("Pending closure requests (human approval)")
    for req in tools.list_pending_closures():
        st.write(f"{req['ref_id']} requested by {req['requested_by']}")
        x, y = st.columns(2)
        if x.button("Approve", key=f"ap{req['id']}"):
            res = tools.review_closure({"ref_id": req["ref_id"], "decision": "approve"})
            (st.success if res.ok else st.error)(res.message)
        if y.button("Reject", key=f"rj{req['id']}"):
            res = tools.review_closure({"ref_id": req["ref_id"], "decision": "reject"})
            (st.success if res.ok else st.error)(res.message)

with tab_assist:
    st.subheader("Assistant (SOP / historical lookup, status routing)")
    question = st.text_input("Ask a question or send a tool call", key="question")
    if st.button("Send") and question.strip():
        embedder, reranker = st.session_state.models
        assistant = Assistant(
            conn,
            tools,
            st.session_state.memory,
            rag_factory=lambda c: HybridRAG.from_db(c, embedder=embedder, reranker=reranker),
        )
        reply = assistant.handle(question)
        (st.error if reply.refused else st.write)(reply.text)
        if reply.rag and reply.rag.stages:
            with st.expander("Pipeline stages (scores)"):
                for name, hits in reply.rag.stages.items():
                    st.write(f"**{name}**: " + ", ".join(f"{c} ({s:.3f})" for c, s in hits[:10]))
        if reply.tool_result and reply.tool_result.repairs:
            st.info("Auto-repairs: " + "; ".join(reply.tool_result.repairs))
    with st.expander("ReAct trace (volatile)"):
        for line in st.session_state.memory.render():
            st.write(line)
    if st.button("Reset circuit breaker (reviewer)"):
        try:
            tools.reset_breaker()
            st.success("Circuit breaker reset.")
        except PharmaError as exc:
            st.error(str(exc))

with tab_audit:
    st.subheader("Audit trail (append-only)")
    ref_filter = st.text_input("Filter by reference", key="audit_ref")
    st.dataframe(tools.get_audit(ref_filter.strip().upper() or None), use_container_width=True)
