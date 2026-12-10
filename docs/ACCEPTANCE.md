# Acceptance Traceability Matrix

Every requirement in the case-study PDF maps to an implementation and a test. Status: all rows are `Done` (built and verified). Rows 28–30, 34 and 36–38 are document artifacts. See `docs/PLAN.md` for the PDF requirement map. A row is `Done` only when its test passes or its artifact is present.

| # | Acceptance case (PDF §) | Implementation | Test (in `tests/`) | Status |
|---|---|---|---|---|
| 1 | Unique reference REF-2026-XXXX on initiation (§2) | `refgen.py` | `test_refgen`: format regex, 500 unique IDs, collision retry, DB UNIQUE | Done |
| 2 | Only the two categories allowed (§2) | enum | `test_schemas`: both accepted, others rejected | Done |
| 3 | Core fields: product, batch, date received, reporter type, description (§2). Reporter type enum: Consumer, Healthcare Professional, Distributor, Other | `IntakeReport` | each field persisted and read back; unknown reporter type rejected | Done |
| 4 | AE extensions (event description, onset date); not required for PQC (§2) | conditional validator | AE missing either -> error; PQC rejects/ignores them | Done |
| 5 | No real patient identifiers solicited (§2, §3) | no PII fields, `extra=forbid`, PII regex | UI field audit; email/phone/name patterns rejected | Done |
| 6 | Missing-field detection with explicit, context-sensitive errors (§2) | `errors.py` | one test per field; AE-specific wording; multiple errors at once | Done |
| 7 | Batch regex `^LOT-\d{5}$` (§6.1) | validator | valid `LOT-88392`; invalid `LOT-1234`, `LOT-123456`, `XLOT-12345`, `lot-12345` (repaired only in tool layer) | Done |
| 8 | Dashboard tabular tracker of saved entries (§2) | Streamlit table | `AppTest`; `list_reports` | Done |
| 9 | Filter by status and report type, combined (§2) | `list_reports(status, category)` | four filter combos; empty-result message | Done |
| 10 | Lifecycle New->In Review->Closed only (§2) | `workflow.py` | 2 allowed; all other pairs raise (matrix over all 9) | Done |
| 11 | Audit: creation timestamp, user actions, status updates (§2) | `audit.py` | create/transition/approve/reject/trip produce ordered rows | Done |
| 12 | Audit has no extraneous personal details (§2) | column whitelist | no description text in any audit row | Done |
| 13 | Audit immutable (§1) | SQLite triggers, no update API | UPDATE/DELETE raises | Done |
| 14 | Local-only, no external APIs (§3) | stdlib sqlite, offline models | socket-connect guard during full run | Done |
| 15 | Python 3.10+ Streamlit app runs (§3, §7.1) | `app.py` | `AppTest` smoke; manual `streamlit run` | Done |
| 16 | Non-clinical limit: no causality/treatment/reportability (§1) | `guardrails.py`, UI disclaimer | "did the drug cause it", "recommend treatment", "is it reportable" -> fixed refusal, no tool/RAG call | Done |
| 17 | Step 1: tool calls validated by Pydantic (§6) | `tools.py` | invalid -> structured error; typo'd keys repaired; unrepairable -> error, no partial write | Done |
| 18 | Step 2: dual memory (§6) | `memory.py` | trace T/A/O order, lost on new session; long-term survives DB reopen | Done |
| 19 | Step 3: deterministic router, 4 routes, before any tool (§6) | `router.py` | greeting/SOP/new report/status routes; same input 100x same route; no tool before routing | Done |
| 20 | Step 4: HITL on In Review->Closed, state frozen (§6) | `workflow.py` | stays In Review; no further transitions; approve closes + audits; reject keeps; self-approval blocked | Done |
| 21 | Step 5: circuit breaker, >2 consecutive same invalid calls (§6) | `breaker.py` | 2 allowed, 3rd trips; success resets; different args/tool resets; open blocks + audits | Done |
| 22 | RAG 1: BM25 k1 1.2–1.5, b 0.75, exact lot/term match (§5) | `bm25.py` | params asserted; `LOT-88392`, "Anaphylaxis" rank 1; long-doc dilution check | Done |
| 23 | RAG 2: 512/64 chunks, cosine, synonyms (§5) | `chunker.py`, `dense.py` | chunk <=512 with 64 overlap; "difficulty breathing" ~ "dyspnea" | Done |
| 24 | RAG 3: RRF top-50 each, k=60 (§5) | `rrf.py` | hand-computed example; both-list doc outranks; dedup; <=100 pool; deterministic ties | Done |
| 25 | RAG 4: cross-encoder, threshold 0.40, top 3–5 (§5) | `rerank.py` | <0.40 dropped; 3–5 returned; none pass -> "no relevant sources" | Done |
| 26 | RAG answers cite sources, zero hallucination (§6) | extractive output | every sentence maps to chunk id; empty corpus | Done |
| 27 | Storage integrity (§7.6) | transactions | failed audit write rolls back report; persistence across restart; FK/UNIQUE enforced | Done |
| 28 | Phase I: CLAUDE.md at root (§4, §7.2) | `CLAUDE.md` | doc-lint test for required sections | Done (file) |
| 29 | Phase II: plan before code (§4, §7.3) | `docs/PLAN.md` | file present | Done (file) |
| 30 | Phase IV: skill dir with 4 checklists (§4, §7.4) | `.claude/skills/pharma-intake-review/` | SKILL.md frontmatter + 4 files; invocation evidence in `docs/review-evidence.md` | Done (files) |
| 31 | Phase V: PostToolUse hook excludes sensitive content (§4, §7.5) | `.claude/settings.json` (matcher `Edit|Write|MultiEdit|NotebookEdit`), `log_edit.py` | valid JSON; hook registered; sample payload with fake description absent from log; line has only `ts`, `tool_name`, `file_path`, `session_id`; same input -> same line | Done |
| 32 | Automated tests: schema, storage, breaker, RAG (§7.6) | `tests/` | `pytest -q` green | Done |
| 33 | Demo: two fictional reports, a transition, multi-stage RAG query, audit records (§7.7) | `data/seed.py`, `docs/DEMO.md` | `test_demo_flow` | Done |
| 34 | Defense Q1–Q5 (§8) | `docs/DEFENSE.md` | file present with 5 answers | Done (file) |
| 35 | Milestones A–D built incrementally (§4) | build order | each milestone ends with green `pytest` | Done |
| 36 | Plan reviewed and approved before code (§7.3) | `docs/PLAN.md` approval line | `Approved by` and `Date` filled before Milestone A | Done |
| 37 | Skill invocation evidence, verdict PASS, no open Blocker/Major (§7.4) | `docs/review-evidence.md` | file present with PASS per checklist | Done |
| 38 | Hook execution log proves deterministic tracking (§7.5) | `logs/edit_audit.log` | excerpt after a real edit; no content | Done |
| 39 | Stage 4 LLM generation: Groq optional; extractive fallback when key absent; guardrails still refuse clinical scope (§5 Stage 4) | `llm/groq_client.py`, `rag/pipeline.py` | no openai/anthropic import in `src`; extractive path still covered; guardrail test unchanged | Done |
| 40 | Intake channels and contact details not stored (§1, §3) | schema has no channel/contact fields | `extra=forbid`; UI field audit | Done |
| 41 | Router routes: greetings -> Direct; SOP lookups -> Hybrid RAG; new submissions -> Intake Form; triage updates -> Status Manager (§6.3) | `router.py` | one test per route plus fallback | Done |
| 42 | Stage 4 prompt builder (`rag/prompt.py`) provides `SYSTEM_RULES`; called at runtime by `llm/groq_client.py` when Groq is configured (§5 Stage 4) | `rag/prompt.py`, `llm/groq_client.py` | `test_prompt_and_demo_run`: pure function, cites chunks, non-clinical rules | Done |
| 43 | Demo evidence is reproducible (§7.7) | `data/demo_run.py` -> `docs/DEMO_OUTPUT.md` | `test_demo_run_generates_evidence_without_description_text` | Done |

| 44 | LLM intent router: Groq function-calling with structured `classify_intent` schema (route enum + reason); deterministic fallback on failure (reviewer P1) | `llm/llm_router.py`, `agent/assistant.py` | `test_router_guardrails`: same 4-route coverage; fallback path covered; guardrails still run first | Done |
| 45 | LLM routing falls back to deterministic regex when Groq token absent or call fails (reviewer P1) | `agent/assistant.py` exception branch | existing router tests pass without Groq; `llm_routed=False` path | Done |
| 46 | Evidence-grounded generation: few-shot system prompt, abstention instruction, weak-evidence flag when max rerank score < 0.55 (reviewer P2) | `llm/groq_client.py`, `rag/pipeline.py`, `config.py` (`WEAK_EVIDENCE_THRESHOLD`) | `test_rag_pipeline`: extractive fallback; no fabricated content in source-verified path | Done |
| 47 | Before/after reranking table in Assistant UI: BM25 rank / Dense rank / RRF rank / Rerank score / Kept columns (reviewer P2) | `app.py` retrieval pipeline expander | `test_app_and_demo`: AppTest smoke; stage keys present in RAGResult | Done |

## Edge cases (beyond the PDF)
Future `date_received`; onset after received; whitespace-only strings; description over 5,000 chars; unicode; double submit creates one report; unknown REF; concurrent transition (rowcount check); SQL-injection strings; empty corpus; stopword-only query; missing model files fall back with a warning.
