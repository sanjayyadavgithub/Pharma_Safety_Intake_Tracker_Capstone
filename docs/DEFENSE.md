# Capstone Defense & Technical Reflection

## 1. Architectural boundary: CLAUDE.md vs. skills
CLAUDE.md holds rules that apply to every task and must always be in context: scope limits (no clinical/regulatory decisions), stack and offline constraints, synthetic-data rules, domain invariants (lifecycle, HITL, breaker), and testing conventions. Skills hold task-specific procedures that are only useful at certain moments, such as the review checklists for data minimization, error handling, auditability and test coverage. Loading them on demand keeps the persistent context short and focused, and lets checklists change without touching the core contract.

The PDF's own phases support this split: Phase I puts the persistent contract in CLAUDE.md, and Phase IV puts the four review checklists (data minimization, error handling, auditability, test coverage) in `.claude/skills/pharma-intake-review`.

## 2. Planning efficiency
Plan Mode (reviewed and approved before any code, per PDF §7.3) forced the data flow to be written down before code: UI -> tools -> workflow -> repository -> DB, with audit written in the same transaction. It surfaced edge cases early: the HITL freeze (closure request vs. status), what "more than 2 consecutive" means for the breaker (3rd failure trips, success resets), onset date vs. received date, double submit, concurrent transitions, and the offline model fallback. It also fixed the RAG parameters and the "no source passes the threshold" behavior up front.

## 3. Governance control: why hooks are deterministic
A hook is code run by the harness on a fixed event (PostToolUse on edit tools). It runs every time, with the same input giving the same output, and it cannot be skipped, talked out of it, or forgotten. Model-driven evaluation is probabilistic and depends on prompt and context. The hook also records only `ts`, `tool_name`, `file_path` and `session_id`, so sensitive content or report descriptions cannot leak into the log by construction. A test feeds it a payload with a fake description and checks the line excludes it. Likewise the guardrail refusal, circuit breaker and HITL freeze are code paths, not model judgement, so the same input always gives the same outcome.

## 4. Multi-stage RAG precision
Each stage covers another's blind spot. BM25 gives exact matches (`LOT-88392`, "Anaphylaxis"). The bi-encoder adds semantic matches ("difficulty breathing" ~ "dyspnea"). RRF (k=60) merges the two rank lists without score normalization and without letting one outlier dominate. The cross-encoder scores query-document pairs jointly and drops anything under 0.40, keeping only 3–5 chunks. Combined with extractive, cited answers and a "no sufficiently relevant sources" fallback, the system never has to invent content. This sharply reduces hallucination risk, though it does not make it provably zero: the corpus quality and the reranker's accuracy still matter.

Deviation from the PDF: Stage 4 there feeds the top chunks to an LLM generation prompt. This prototype has no LLM (local-only constraint), so answers are extractive quotes with chunk citations. That removes generation-time hallucination entirely, at the cost of fluency. An LLM could be added later behind the isolated prompt builder, with approval.

## 5. Production readiness
Required before production:
- **Security:** authentication and role-based access (reviewer vs. operator), session management, encrypted storage and backups, input hardening, dependency scanning, secrets management.
- **Compliance:** validated system (e.g., 21 CFR Part 11 / GxP: e-signatures, tamper-evident audit with hashing or WORM storage), retention and data-subject policies, formal PV process integration, real privacy review and PII handling.
- **Infrastructure:** replace SQLite with a managed, replicated database; multi-user concurrency; monitoring and alerting; CI/CD with validation evidence; disaster recovery; model governance for the retrieval models and versioned corpora.
- **Human oversight:** the HITL closure approval becomes authenticated e-signature with named reviewer roles instead of a synthetic reviewer id.
- **Scope:** the non-clinical boundary stays. Causality and reportability decisions remain with qualified humans and enterprise PV systems.
