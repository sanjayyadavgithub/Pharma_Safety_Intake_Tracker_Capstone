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
    st.divider()
    st.subheader("LLM Configuration")
    groq_enabled = st.checkbox(
        "Enable Groq LLM generation",
        value=st.session_state.get("groq_enabled", False),
        help="When enabled, the Assistant tab will generate answers via Groq instead of returning raw excerpts.",
    )
    st.session_state.groq_enabled = groq_enabled
    if groq_enabled:
        groq_token = st.text_input(
            "Groq API key",
            type="password",
            value=st.session_state.get("groq_token", ""),
            help="Get a free key at console.groq.com",
        )
        st.session_state.groq_token = groq_token
        model_list = list(config.GROQ_MODELS)
        saved_model = st.session_state.get("groq_model", model_list[0])
        default_index = model_list.index(saved_model) if saved_model in model_list else 0
        groq_model = st.selectbox("Model", model_list, index=default_index)
        st.session_state.groq_model = groq_model
        if not groq_token:
            st.caption("Enter your Groq API key to enable generation.")
    else:
        st.session_state.groq_token = None
        st.session_state.groq_model = None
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
        _groq_token = st.session_state.get("groq_token") if st.session_state.get("groq_enabled") else None
        _groq_model = st.session_state.get("groq_model") if st.session_state.get("groq_enabled") else None
        assistant = Assistant(
            conn,
            tools,
            st.session_state.memory,
            rag_factory=lambda c: HybridRAG.from_db(
                c, embedder=embedder, reranker=reranker,
                groq_token=_groq_token, groq_model=_groq_model,
            ),
            groq_token=_groq_token,
            groq_model=_groq_model,
        )
        reply = assistant.handle(question)
        (st.error if reply.refused else st.write)(reply.text)
        if reply.llm_routed:
            st.caption(f"Intent classified by Groq LLM ({_groq_model}).")
        if reply.rag and reply.rag.llm_generated:
            st.caption(f"Answer generated by Groq ({_groq_model}). Always verify against cited sources.")
        elif reply.rag and reply.rag.found:
            st.caption("Extractive answer — no LLM. Enable Groq LLM in the sidebar for generated answers.")
        if reply.rag and reply.rag.stages:
            with st.expander("Retrieval pipeline — before / after reranking"):
                stages = reply.rag.stages
                bm25_rank = {c: i + 1 for i, (c, _) in enumerate(stages.get("bm25", []))}
                dense_rank = {c: i + 1 for i, (c, _) in enumerate(stages.get("dense", []))}
                rrf_rank = {c: i + 1 for i, (c, _) in enumerate(stages.get("rrf", []))}
                kept_ids = {c for c, _ in stages.get("rerank", [])}
                rerank_score = {c: s for c, s in stages.get("rerank", [])}
                all_ids = list(dict.fromkeys(
                    [c for c, _ in stages.get("rrf", [])]
                    + [c for c, _ in stages.get("rerank", [])]
                ))
                rows = [
                    {
                        "Chunk": cid,
                        "BM25 rank": bm25_rank.get(cid, "—"),
                        "Dense rank": dense_rank.get(cid, "—"),
                        "RRF rank": rrf_rank.get(cid, "—"),
                        "Rerank score": f"{rerank_score[cid]:.3f}" if cid in rerank_score else "—",
                        "Kept": "✓" if cid in kept_ids else "",
                    }
                    for cid in all_ids[:20]
                ]
                st.dataframe(rows, use_container_width=True)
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
