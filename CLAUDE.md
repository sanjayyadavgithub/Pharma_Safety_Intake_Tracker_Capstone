# CLAUDE.md — Pharma Safety Intake & Triage Tracker

Persistent contract for AI coding agents working in this repo. Source of truth: `Pharma_Safety_Intake_Tracker_Advanced_Capstone_Case_Study.pdf`.

## 1. Scope boundary (hard limits)
- Training prototype. **Synthetic, fictional data only.**
- The app must **NEVER** assess causality, recommend medical treatment, determine regulatory reportability, replace enterprise pharmacovigilance systems, or make clinical/regulatory decisions.
- Requests of that kind get a fixed refusal from `agent/guardrails.py`, before any tool or RAG call.
- Do not add features outside `docs/PLAN.md` without asking.

## 2. Stack
- Python 3.10+, Streamlit UI, Pydantic v2, SQLite (stdlib `sqlite3`) in `data/tracker.db`.
- Strictly local by default: no remote DB, no telemetry. Embedding and reranking models run offline.
- RAG: BM25, bi-encoder (sentence-transformers, local), RRF, cross-encoder. Deterministic fallbacks exist for tests.
- Optional Groq LLM for intent routing and answer generation (user supplies API key in sidebar). Without a key the app falls back to deterministic routing and extractive cited answers.

## 3. Data privacy
- No real names, patient identifiers, contact details or medical history, anywhere (code, fixtures, docs, logs).
- Fixtures use obviously fake values (`Product Alpha`, `LOT-00001`).
- The form must not contain patient name/age/DOB fields. Free text is screened for PII-like patterns (email, phone, SSN-like, "patient name:").
- Audit rows and hook logs must **never** contain description text.
- Audit actor = synthetic operator id/role only.

## 4. Domain rules
- Reference ID: `REF-<year>-<4 digits>`, unique (DB UNIQUE + retry).
- Categories: `Suspected Adverse Event`, `Product Quality Complaint`.
- Mandatory: product_name, batch_id, date_received, reporter_type, description.
- Reporter types (enum): `Consumer`, `Healthcare Professional`, `Distributor`, `Other`. Anything else is rejected.
- Batch format: `^LOT-\d{5}$` (e.g. `LOT-88392`). The strict schema never repairs; auto-repair (`lot-12345` -> `LOT-12345`) happens only in the tool layer.
- Intake channels (email, telephone) are context only. No contact details are stored.
- Dashboard: tabular tracker of saved entries with dynamic filters by status and report type (combinable).
- Audit trail records: creation timestamp, user actions, status updates. Nothing else personal.
- Adverse Event also requires event_description and event_onset_date (onset <= date_received, not in future). They are rejected/ignored for quality complaints.
- Errors are explicit and context-sensitive; they name the field and the rule.
- Lifecycle: `New -> In Review -> Closed` only. No skips, no backward moves, nothing leaves Closed.
- HITL gate: In Review -> Closed creates a pending closure request. The status stays frozen until a reviewer (not the requester) records approval in the audit trail.
- Circuit breaker: same tool + same invalid-argument signature, more than 2 consecutive times (3rd failure) halts execution. A success or a different signature resets it.
- Router: when Groq is configured, intent is classified by an LLM via function calling (structured `classify_intent` schema with a `route` enum). Without Groq it falls back to the deterministic regex router. Either way guardrails always run first. Routes: Direct (greetings) / Hybrid RAG (SOP lookups) / Intake Form (new submissions) / Status Manager (triage updates).
- Control plane (PDF §6), all five steps are mandatory:
  1. Type-safe tools (`submit_intake_report`, `update_status`): Pydantic + strict regex; typos get auto-repair or a structured validation error, never a partial write.
  2. Dual memory: short-term ReAct (Thought-Action-Observation) trace is volatile; long-term state (reports, transitions, audit) lives in SQLite.
  3. Deterministic semantic router (above).
  4. HITL gate (above), returns `PENDING_HUMAN_APPROVAL`.
  5. Circuit breaker + guardrails (above and section 1).
- RAG parameters (from `config.py`, never hard-coded elsewhere):
  - BM25: k1=1.4 (allowed 1.2–1.5), b=0.75
  - Chunks: 512 tokens, 64 overlap
  - Candidates: top-50 per retriever
  - RRF: k=60
  - Reranker: threshold 0.40, return top 3–5
  - If nothing passes: "No sufficiently relevant sources found". Never invent.
- RAG stages in order: (1) BM25 lexical (lot IDs and terms like `Anaphylaxis` as exact tokens, length normalization via b) -> (2) bi-encoder dense, cosine, synonyms (`difficulty breathing` ~ `dyspnea`) -> (3) RRF over both top-50 lists, no score normalization -> (4) cross-encoder rerank with threshold and top 3–5.
- RAG corpus: SOPs plus saved report descriptions (historical lookups). Fictional only.
- Stage 4 LLM generation (PDF §5): when Groq is enabled, the top 3–5 reranked chunks are passed to `llm/groq_client.py` which calls the Groq API with a structured system prompt, few-shot examples, and an abstention instruction for weak evidence (max score < `WEAK_EVIDENCE_THRESHOLD = 0.55`). Without Groq the pipeline returns extractive cited answers (safe fallback). The prompt template lives in `rag/prompt.py`.

## 5. Architecture
Layering: `app.py (UI) -> tools -> workflow/repository -> db`. The UI never writes SQL. See the layout in `docs/PLAN.md`.
Audit log is append-only (SQLite triggers block UPDATE/DELETE). A report row and its audit row are written in one transaction.

## 6. Coding guidelines
- Type hints everywhere; Pydantic (`extra="forbid"`) at every boundary.
- Parameterized SQL only. No bare `except`. No secrets. Small modules, matching surrounding style.
- Constants live in `config.py`.

## 7. Testing
- `pytest -q` must pass before work is called done.
- `tests/` mirrors `src/pharma_intake/`. Use temp DBs, fallback models, and no network (an offline guard test exists).
- Every row in `docs/ACCEPTANCE.md` has a test or artifact. Add the test when adding behavior.

## 8. Workflow
- Five phases (PDF §4): I CLAUDE.md -> II Plan Mode -> III incremental build -> IV review skill -> V governance hook.
- Plan Mode first (plan reviewed and approved before any code), then milestones A (skeleton) -> B (form & schemas) -> C (validation & persistence) -> D (dashboard & lifecycle), then agent layer and RAG. Each milestone ends with green `pytest -q`.
- Run the `pharma-intake-review` skill before finishing and save its output to `docs/review-evidence.md`. Fix all Blocker/Major findings.
- The PostToolUse hook (matcher `Edit|Write|MultiEdit|NotebookEdit`, registered in `.claude/settings.json`, script `.claude/hooks/log_edit.py`) logs only `ts`, `tool_name`, `file_path`, `session_id` to `logs/edit_audit.log`. Never descriptions or file content. It is deterministic: same event, same log line. Do not weaken it or edit `.claude/settings.json` hooks without asking.
- Deliverables (PDF §7): working app, CLAUDE.md, Plan Mode output (`docs/PLAN.md`), review skill + invocation evidence, hook + execution log, automated tests (schema, storage, breaker, RAG), demo evidence (`docs/DEMO.md`, generated output in `docs/DEMO_OUTPUT.md` via `data/demo_run.py`: two fictional reports, a status transition, a multi-stage RAG query, audit records). Defense Q1–Q5 live in `docs/DEFENSE.md`.

## 9. CLAUDE.md vs skills
CLAUDE.md holds always-on rules (scope, stack, privacy, domain invariants). Skills hold on-demand, task-specific checklists (review) so they don't consume context every session.
