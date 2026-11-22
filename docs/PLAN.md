# Implementation Plan — Pharma Safety Intake & Triage Tracker

## Context
A local, synthetic-data-only Streamlit app for intake, validation, dashboard tracking, status lifecycle and immutable audit logging, plus a 4-stage hybrid RAG pipeline and a 5-step agentic control plane. Governance artifacts: CLAUDE.md, this plan, a review skill, a PostToolUse hook, and a test suite.

## Status and approval
Source of truth: `Pharma_Safety_Intake_Tracker_Advanced_Capstone_Case_Study.pdf`. Plan status: **Approved.** No code was written before approval. Record the approver and date here: `Approved by: _____Sanjay_  Date: ___6 OCT 26___`.

## Safety and regulatory boundaries (PDF §1)
- Training prototype, synthetic fictional data only. Zero PII, real patient names or medical history.
- The app never assesses causality, recommends treatment, determines reportability, replaces enterprise PV systems, or makes clinical/regulatory decisions. `guardrails.py` returns a fixed refusal before any tool or RAG call.
- Strictly local: no cloud, external APIs, remote DB or telemetry.

## PDF requirement map
| PDF § | Requirement | Plan item |
|---|---|---|
| 2 | Unique reference `REF-2026-XXXX` | B: `refgen.py` (UNIQUE + retry) |
| 2 | Two categories | B: category enum |
| 2 | Core fields: product, batch/lot, date received, reporter type, description | B: `IntakeReport` |
| 2 | AE extensions: event description + onset date, no patient identifiers | B: conditional validator, PII guard |
| 2 | Mandatory-field validation, explicit context-sensitive errors | C: `errors.py` |
| 2 | Dashboard with filters by status and type | D: table + `list_reports(status, category)` |
| 2 | Lifecycle New -> In Review -> Closed | D: `workflow.py` |
| 2 | Local audit trail, no extraneous personal details | C: `audit.py`, whitelist columns, append-only triggers |
| 3 | Python 3.10+, Streamlit, SQLite, local only, synthetic data | A: skeleton, offline guard test |
| 4 | Phases I–V | see "Governance phases" |
| 5 | 4-stage hybrid RAG | F |
| 6 | 5-step control plane | E |
| 7 | Deliverables 1–7 | see "Deliverables" |
| 8 | Defense Q1–Q5 | `docs/DEFENSE.md` |

## Governance phases (PDF §4)
| Phase | Artifact | Done check |
|---|---|---|
| I Persistent guidance | root `CLAUDE.md`: scope, coding guidelines, testing, fictional-data handling | file exists with all sections |
| II Plan Mode | this file, reviewed and approved before code | approval line above filled |
| III Incremental build | milestones A–D, then E–G | `pytest -q` green at each milestone |
| IV Review skill | `.claude/skills/pharma-intake-review/` with 4 checklists (data minimization, error handling, auditability, test coverage) | `docs/review-evidence.md` saved, verdict PASS |
| V Governance hook | PostToolUse hook in `.claude/settings.json` -> `.claude/hooks/log_edit.py` -> `logs/edit_audit.log` | log line has no description or content |

## Deliverables (PDF §7)
1. Working Streamlit app: intake, validation, dashboard, status transitions, hybrid RAG lookup.
2. `CLAUDE.md`.
3. Plan Mode output: this file.
4. Review skill `SKILL.md` + invocation evidence (`docs/review-evidence.md`).
5. Governance hook: registered settings + execution log.
6. Automated tests: schema validation, storage integrity, circuit breaker limits, RAG retrieval.
7. Demo evidence: two fictional reports, one status transition, one multi-stage RAG query, audit records (`docs/DEMO.md`).

## Decisions
- Reporter type enum: `Consumer`, `Healthcare Professional`, `Distributor`, `Other` (the PDF names the field but not its values).
- Intake channels (email, telephone) are not stored; no contact details.
- Documented deviation: the PDF's Stage 4 passes chunks to an LLM prompt. This project has no LLM; answers are extractive with citations, which supports zero hallucination.
- SQLite (`data/tracker.db`) for persistence, long-term memory and audit.
- Offline models behind `Embedder` / `Reranker` interfaces. Defaults are `all-MiniLM-L6-v2` and `cross-encoder/ms-marco-MiniLM-L-6-v2` (sigmoid-normalized). Deterministic fallbacks (hashing TF-IDF embedder, token-overlap reranker) are used in tests and when models are missing.
- No LLM and no external API. RAG output is extractive, with citations. The prompt builder is isolated.
- Agent tool calls are driven by the deterministic router; the UI uses the same tool layer.

## Layout
The application lives in `pharma_intake_tracker/` (all paths below are relative to it). `CLAUDE.md`, `docs/` and `.claude/` stay at the repo root. Tests: `cd pharma_intake_tracker && pytest -q`; run: `streamlit run app.py`. Extra helper: `rag/text.py` (shared tokenizer).
```
CLAUDE.md  requirements.txt  pytest.ini  app.py
src/pharma_intake/
  config.py schemas.py errors.py refgen.py db.py repository.py audit.py workflow.py tools.py
  agent/{router,memory,breaker,guardrails}.py
  rag/{corpus,chunker,bm25,dense,rrf,rerank,pipeline,prompt}.py
data/sops/*.md  data/seed.py  data/demo_run.py
tests/
.claude/skills/pharma-intake-review/{SKILL.md,checklists/*.md}
.claude/settings.json  .claude/hooks/log_edit.py
docs/{PLAN,ACCEPTANCE,DEMO,DEMO_OUTPUT,DEFENSE,review-evidence}.md
```

## Milestones
**A. Skeleton.** Folders, requirements, config, DB init, empty Streamlit tabs (Intake | Dashboard | Assistant | Audit), pytest green.

**B. Intake form & schemas.** Enums for category and reporter type. `IntakeReport` with `extra="forbid"`, batch regex, date rules, and conditional AE fields. PII-pattern guard. `refgen.py`.

**C. Validation & persistence.** Context-sensitive error mapping from `ValidationError`. Atomic report + audit save. Audit whitelist columns (UTC timestamp, action, ref_id, actor, from/to status).

**D. Dashboard & lifecycle.** Table with status/type filters and ref search. State machine (New->In Review, In Review->Closed only). HITL closure request, reviewer approve/reject, self-approval blocked. Optimistic update (`WHERE status=?`, check rowcount).

**E. Agent control plane.**
1. Typed tools with Pydantic `Args`, auto-repair (key aliases, case/whitespace, `lot-12345` -> `LOT-12345`, difflib key matching), structured `ToolValidationError`.
2. Short-term ReAct trace (volatile) and long-term SQLite memory.
3. Deterministic router, priority: guardrail refusal > greeting > status > intake > RAG > fallback.
4. HITL gate, returns `PENDING_HUMAN_APPROVAL`.
5. Circuit breaker keyed on (tool, canonical JSON args); trips on the 3rd consecutive invalid call, audits `CIRCUIT_TRIPPED`.

**F. Hybrid RAG.** Corpus = SOPs + saved report descriptions. Chunk 512/64. BM25 top-50 (lot IDs kept as exact tokens). Dense cosine top-50. RRF `1/(60+rank)` with dedup and deterministic ties. Cross-encoder rerank, drop < 0.40, keep top 3–5, otherwise a "no sources" answer. Non-clinical guardrail runs before retrieval.

**G. Governance.** CLAUDE.md, review skill with 4 checklists, PostToolUse hook (matcher `Edit|Write|MultiEdit|NotebookEdit`) writing only `{ts, tool_name, file_path, session_id}`. Demo and defense docs.

## Control-plane enforcement (PDF §6)
| Step | Mechanism | Test focus |
|---|---|---|
| 1 Type-safe tool validation | Pydantic `Args` for `submit_intake_report`, `update_status`; regex `^LOT-\d{5}$`; auto-repair or structured error | typos repaired; unrepairable -> error, no partial write |
| 2 Dual memory | volatile ReAct trace; SQLite long-term state, transitions, audit | trace lost on new session; state survives reopen |
| 3 Deterministic router | Direct (greetings), Hybrid RAG (SOP lookups), Intake Form (new), Status Manager (triage); runs before any tool | same input -> same route |
| 4 HITL gate | In Review -> Closed becomes a pending request; frozen until a different reviewer's approval is in the audit trail | self-approval blocked; reject keeps In Review |
| 5 Circuit breaker + guardrails | key = (tool, canonical args); more than 2 consecutive invalid calls (3rd) halts; success or new signature resets | 2 allowed, 3rd trips, audited |

## Hook specification (Phase V)
- Event: PostToolUse, matcher `Edit|Write|MultiEdit|NotebookEdit`.
- Logged fields: `ts` (UTC), `tool_name`, `file_path`, `session_id`. Nothing from `tool_input` content or any description.
- Deterministic: plain script, no model call. Test: a payload with a fake description yields a line without it.
- Changing the hook configuration requires user approval.

## Edge cases beyond the PDF
Future dates, onset after received, whitespace-only text, 5,000-char cap, unicode, double submit, unknown REF, concurrent transition, SQL injection strings, empty corpus, stopword-only query, missing model files.

## Verification
1. `pip install -r requirements.txt && pytest -q` (green, including offline socket guard).
2. `streamlit run app.py`: submit one AE and one PQC; trigger missing-field and bad-lot errors; filter; New->In Review; request closure, confirm frozen, approve as reviewer; ask RAG questions; check Audit tab.
3. Edit a file, confirm `logs/edit_audit.log` gets a content-free line. Run `/pharma-intake-review`, save output.
4. Every row in `docs/ACCEPTANCE.md` has a passing test or a present artifact.
