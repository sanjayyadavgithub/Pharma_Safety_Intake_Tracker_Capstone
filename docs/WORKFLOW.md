# Project Workflow — Step by Step

Follows the five phases in the case study. Each step lists its output and its "done" check.

## Phase I — Persistent guidance
1. Create root `CLAUDE.md` (scope, stack, privacy, domain rules, testing). **Done:** file exists, has all required sections.

## Phase II — Architectural planning
2. Enter Plan Mode, read the PDF, produce the blueprint (`docs/PLAN.md`) and the traceability matrix (`docs/ACCEPTANCE.md`). Fill the `Approved by` / `Date` line in PLAN.md after review. **Done:** plan approved before any code (ACCEPTANCE row 36).

## Phase III — Incremental construction
3. **Milestone A — Skeleton.** Create folders, `requirements.txt`, `pytest.ini`, `config.py`, DB init, empty Streamlit tabs. **Done:** `pytest -q` and `streamlit run app.py` start cleanly.
4. **Milestone B — Intake form & schemas.** Enums (category; reporter type: Consumer, Healthcare Professional, Distributor, Other), `IntakeReport` (batch regex, date rules, AE-only fields, `extra="forbid"`), PII guard, `refgen.py`, form UI with no patient or contact fields. **Done:** schema and refgen tests pass.
5. **Milestone C — Validation & persistence.** Context-sensitive error messages, `repository.py`, append-only `audit.py`, report + audit saved in one transaction. **Done:** missing-field, rollback and audit-immutability tests pass.
6. **Milestone D — Dashboard & lifecycle.** Table with combinable status/type filters, state machine (New -> In Review -> Closed), HITL closure request and reviewer approval. **Done:** all 9 transition pairs tested; closure stays frozen until approval.
7. **Agent control plane.** In this order:
   1. Typed tool validation with auto-repair (`tools.py`).
   2. Short-term ReAct trace and long-term SQLite memory (`memory.py`).
   3. Deterministic router and non-clinical guardrails (`router.py`, `guardrails.py`).
   4. HITL gate wired into `update_status`.
   5. Circuit breaker (`breaker.py`).

   **Done:** router, breaker, guardrail and tool tests pass.
8. **Hybrid RAG.** (No LLM: documented deviation from PDF Stage 4, answers are extractive and cited.) Corpus and chunker (512/64) -> BM25 (top-50) -> dense cosine (top-50) -> RRF (k=60) -> cross-encoder rerank (>= 0.40, top 3–5) -> cited extractive answer; add the Assistant tab. **Done:** each stage has its own test, plus an end-to-end query test.

## Phase IV — Specialized review skill
9. Create `.claude/skills/pharma-intake-review/` with `SKILL.md` and the 4 checklists. Run `/pharma-intake-review` on the code and save the output to `docs/review-evidence.md`. Fix all Blocker/Major findings. **Done:** review verdict PASS.

## Phase V — Deterministic governance hook
10. Write `.claude/hooks/log_edit.py` and register a PostToolUse hook in `.claude/settings.json` (matcher `Edit|Write|MultiEdit|NotebookEdit`). It logs only `ts`, `tool_name`, `file_path` and `session_id` to `logs/edit_audit.log`, with no model call. Changing the hook configuration needs user approval. **Done:** hook test shows a fake description never reaches the log; a real edit adds a line (ACCEPTANCE rows 31, 38).

## Verification and delivery
11. Run `pytest -q` (all green, offline guard included).
12. Run the demo script in `docs/DEMO.md`: two fictional reports, one status transition with HITL approval, one multi-stage RAG query, audit records. Capture screenshots and logs.
13. Complete `docs/DEFENSE.md` and tick every row in `docs/ACCEPTANCE.md`. **Done:** all 41 rows have a passing test or present artifact, and all seven PDF §7 deliverables exist (app, CLAUDE.md, plan, skill + evidence, hook + log, tests, demo evidence).

## Runtime flow (one user message)
```
User input
  -> Guardrail (refuse causality / treatment / reportability)
  -> Router (Direct | Hybrid RAG | Intake Form | Status Manager)
  -> Tool call validated by Pydantic (auto-repair or structured error)
  -> Circuit breaker check (3rd identical invalid call halts)
  -> Execute: workflow / repository / RAG   [In Review -> Closed => HITL approval]
  -> Audit row written (same transaction)
  -> Response (with RAG citations) + ReAct trace updated
```

## Report lifecycle
```
New --(start review)--> In Review --(request closure)--> [pending human approval]
                                                            |-- approve (other reviewer) --> Closed
                                                            |-- reject --> In Review
```
