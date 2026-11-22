# Pharma Safety Intake & Triage Tracker

> **Capstone Case Study Prototype**  
> Strict Governance, Hybrid RAG, 5-Step Agent Control Plane, and Immutable Audit Logging for Pharmacovigilance Intake.

---

## 1. Executive Summary & Safety Scope Boundary

The **Pharma Safety Intake & Triage Tracker** is a local, offline, synthetic-data-only pharmacovigilance (PV) intake and triage system. It demonstrates how to combine agentic control planes, hybrid search retrieval, and strict governance to build trustworthy healthcare and life-sciences AI applications.

### Hard Safety & Regulatory Boundaries
* **Training Prototype Only:** Operates strictly on synthetic, fictional data (e.g., `Product Alpha`, `LOT-88392`).
* **Non-Clinical Boundary:** The system **never** assesses medical causality (e.g., *"did drug X cause symptom Y?"*), never recommends medical treatment or dosage modifications, never determines regulatory reportability (e.g., 15-day alert / SUSAR reportability), and never replaces enterprise pharmacovigilance databases.
* **Immediate Refusal Guardrail:** Any incoming request touching causality, clinical guidance, or regulatory determination triggers a deterministic refusal from `agent/guardrails.py` prior to tool invocation or RAG execution.
* **Data Minimization & Privacy:** No real patient identifiers (names, dates of birth, contact details) are solicited or stored. All free text is screened against PII patterns (email, phone, SSN, "patient name:"). Audit logs and tool-hook logs **never** capture free-text descriptions or user payload content.

---

## 2. System Architecture & Layered Design

The application follows a strictly decoupled, **6-layer unidirectional architecture**. Each layer has distinct responsibilities, explicit boundaries, and zero circular dependencies. Most importantly, the presentation layer (UI) has **zero direct access to database SQL**—all interactions pass through the typed tool API.

```
+----------------------------------------------------------------------------------+
|                    Layer 1: Presentation & UI Layer (app.py)                     |
|            [ Intake Tab ]   [ Dashboard Tab ]   [ Assistant Tab ]   [ Audit Tab ]|
+----------------------------------------+-----------------------------------------+
                                         |
                                         v
+----------------------------------------------------------------------------------+
|               Layer 2: Safety Interception & Intent Routing Layer                |
|       - Guardrails (guardrails.py): Fixed refusal for clinical / causality       |
|       - Semantic Router (router.py): Deterministic intent classification         |
+----------------------------------------+-----------------------------------------+
                                         |
                                         v
+----------------------------------------------------------------------------------+
|              Layer 3: Agent Control Plane & Typed Tools (tools.py)               |
|       - Circuit Breaker (breaker.py): Halts on 3rd identical invalid call        |
|       - Pydantic v2 Schema Validation: extra="forbid", strict regexes            |
|       - Tolerant Auto-Repair: Key aliasing, case folding, LOT-NNNNN fixing       |
+----------------------------------------+-----------------------------------------+
                                         |
                    +--------------------+--------------------+
                    |                                         |
                    v                                         v
+---------------------------------------+ +---------------------------------------+
|   Layer 4: Business Logic & Workflow  | |        Layer 5: Hybrid RAG Engine     |
|   State Machine (workflow.py)         | |        (rag/pipeline.py)              |
|   - Unidirectional: New->Review->Close| |   - Stage 1: BM25 Lexical Search      |
|   - HITL Gate: In Review -> Closed    | |   - Stage 2: Bi-Encoder Dense Search  |
|   - Role separation & anti-self-appr. | |   - Stage 3: Reciprocal Rank Fusion   |
|   - Reference generator (refgen.py)   | |   - Stage 4: Cross-Encoder Reranker   |
+-------------------+-------------------+ +-------------------+-------------------+
                    |                                         |
                    +--------------------+--------------------+
                                         |
                                         v
+----------------------------------------------------------------------------------+
|           Layer 6: Persistence, Data Access & Audit Layer (repository.py)        |
|       - Parameterized SQLite Queries (db.py, tracker.db)                         |
|       - Atomic Transactions: Report Write + Audit Row committed together         |
|       - Append-Only Audit Trail: SQLite Triggers block UPDATE & DELETE           |
+----------------------------------------------------------------------------------+
```

### Detailed Layer Breakdown

#### Layer 1: Presentation & Interaction Layer (`pharma_intake_tracker/app.py`)
- **Technology:** Streamlit (`layout="wide"`, 4 isolated tabs).
- **Session State Management:** Holds database connection, circuit breaker state, short-term volatile memory, and offline retrieval model handles.
- **Operator Context:** Captures synthetic operator identity (`Actor(actor_id='op-001', role='operator')`).
- **Invariant:** **No SQL in UI.** Forms and buttons invoke methods on `ToolBox` (`submit_intake_report`, `update_status`, `list_reports`, `review_closure`).

#### Layer 2: Safety Interception & Intent Routing Layer (`pharma_intake/agent/`)
- **Non-Clinical Guardrails (`guardrails.py`):** Pre-execution regex filter scanning for causality (*"did the drug cause..."*), treatment advice (*"how to treat..."*), and regulatory reportability (*"is this 15-day reportable?"*). Returns an instant refusal response before any tool or RAG stage executes.
- **Deterministic Semantic Router (`router.py`):** A pure, deterministic function mapping user input to one of four execution paths:
  1. `Direct`: Greetings and assistance overview.
  2. `Intake Form`: Creation of new adverse event or quality complaint records.
  3. `Status Manager`: Lifecycle changes and triage requests referencing a `REF-YYYY-NNNN`.
  4. `Hybrid RAG`: SOP procedural inquiries and historical batch lookups.

#### Layer 3: Agent Control Plane & Typed Tools (`pharma_intake/tools.py`)
- **Single Point of Entry (`ToolBox`):** All programmatic operations execute through typed methods returning a uniform `ToolResult` model (`ok`, `code`, `message`, `data`, `repairs`, `errors`).
- **Circuit Breaker Integration (`breaker.py`):** Calculates a canonical SHA-256 hash of tool parameters. Repeated identical invalid calls trip the breaker at the 3rd attempt, halting further execution.
- **Tolerant Auto-Repair Engine:** Transparently fixes common discrepancies (e.g., alias mapping `lot -> batch_id`, case-insensitivity, and regex normalization `lot-12345` $\rightarrow$ `LOT-12345`).
- **Strict Error Formatting (`errors.py`):** Irreparable inputs trigger structured, field-specific error messages naming the field and the violated business rule without writing partial data.

#### Layer 4: Business Logic & Workflow State Machine (`pharma_intake/workflow.py`)
- **Unidirectional State Machine:** Governs report lifecycle transitions:
  $$\text{New} \longrightarrow \text{In Review} \longrightarrow \text{Closed}$$
  Backward transitions, state skipping (e.g., `New -> Closed`), and mutations of `Closed` records are strictly blocked.
- **Human-in-the-Loop (HITL) Gate:** Attempting to transition `In Review -> Closed` creates a `closure_requests` record and yields `PENDING_HUMAN_APPROVAL`. The report status stays frozen in `In Review`.
- **Dual-Actor Approval & Role Segregation:** Closure requires an explicit review action (`review_closure`) by a user with `Role.REVIEWER`. Self-approval (where the reviewer matches the requester) is rejected with `SelfApproval`.
- **Reference Identifier Generation (`refgen.py`):** Generates collision-resistant identifiers matching `REF-YYYY-NNNN` with cryptographic retry loops.

#### Layer 5: Hybrid RAG Engine (`pharma_intake/rag/`)
- **Corpus Builder (`corpus.py`, `chunker.py`):** Indexes local SOP markdown files and historical report descriptions into 512-token chunks with 64-token overlaps.
- **Multi-Stage Fusion Pipeline (`pipeline.py`):**
  - *Sparse Search (`bm25.py`):* Exact token matching ($k_1=1.4, b=0.75$) prioritizing batch codes (`LOT-88392`) and medical entities.
  - *Dense Search (`dense.py`):* Bi-encoder cosine similarity capturing semantic synonyms.
  - *Fusion (`rrf.py`):* Reciprocal Rank Fusion ($k=60$) over the top-50 candidate pools.
  - *Re-Ranking (`rerank.py`):* Cross-encoder scoring with a strict $0.40$ cutoff.
- **Extractive Citation Generation:** Chunks passing the threshold generate verbatim excerpts with bracketed source citations `[source#chunk_id]`. If no chunks qualify, a fixed fallback string is returned.

#### Layer 6: Persistence, Data Access & Audit Layer (`pharma_intake/repository.py`, `audit.py`, `db.py`)
- **Database Engine:** Standard library `sqlite3` using parameterized SQL queries.
- **Atomic Transactions:** Both report creation/mutation and its corresponding audit log entry are wrapped in a single database transaction (`with conn:`), ensuring rollback on failure.
- **Immutable Audit Trail:** SQLite database triggers (`trg_audit_no_update`, `trg_audit_no_delete`) raise an `ABORT` exception if any process attempts to modify or delete audit rows.
- **Data Minimization in Storage:** Whitelisted audit columns store only timestamp, action, reference ID, synthetic actor, role, and prior/new status. Description text is strictly forbidden from entering audit records.

---

### Layer Interactions & Boundary Rules

| Layer | Primary Modules | Primary Responsibility | Hard Boundary Invariant |
|---|---|---|---|
| **1. UI** | `app.py` | Renders 4 tabs, session state, operator context | **No direct DB queries or SQL execution** |
| **2. Router & Guardrails** | `guardrails.py`, `router.py` | Safety filtering and deterministic intent classification | **Runs before any tool or RAG retrieval** |
| **3. Tools & Control Plane** | `tools.py`, `breaker.py`, `schemas.py` | Auto-repair, Pydantic validation, circuit breaker | **Zero partial writes; 3x failure halts execution** |
| **4. Workflow & Lifecycle** | `workflow.py`, `refgen.py` | State machine enforcement and HITL closure approval | **No self-approval; report frozen pending review** |
| **5. Hybrid RAG** | `pipeline.py`, `bm25.py`, `dense.py`, `rrf.py`, `rerank.py` | 4-stage search over SOPs and historical reports | **Extractive citations only; zero hallucinated text** |
| **6. Persistence & Audit** | `repository.py`, `audit.py`, `db.py` | Parameterized persistence and append-only audit trail | **Audit table is immutable via DB triggers; no PII** |

---

### End-to-End Architectural Flow Diagram

```mermaid
flowchart TD
    User([User / Operator / Assistant]) --> Guardrails[1. Non-Clinical Guardrails\nagent/guardrails.py]
    Guardrails -- Violates Non-Clinical Boundary --> Refusal[Fixed Refusal Response\nNo Tools / No RAG]
    Guardrails -- Cleared --> Router[2. Deterministic Semantic Router\nagent/router.py]

    Router -->|Greeting / Help| DirectRoute[Direct Help Output]
    Router -->|New Report| IntakeRoute[submit_intake_report\nToolBox API]
    Router -->|Status Action| StatusRoute[update_status / review_closure\nToolBox API]
    Router -->|SOP / History Query| RAGRoute[4-Stage Hybrid RAG Pipeline\nrag/pipeline.py]

    subgraph ControlPlane [Agent Control Plane & Persistence Layer]
        IntakeRoute --> Breaker{3. Circuit Breaker\nagent/breaker.py}
        StatusRoute --> Breaker
        Breaker -- 3x Same Failure --> CircuitTrip[Trip Breaker & Audit Event]
        Breaker -- Allowed --> Validation[4. Pydantic v2 Validation\n& Auto-Repair]
        
        Validation --> StateMachine{5. State Machine\n& HITL Gate}
        StateMachine -->|New -> In Review| StatusUpdate[Update Status to In Review]
        StateMachine -->|In Review -> Closed| HITLFreeze[Freeze Status in In Review\nCreate Pending Closure Request]
        StateMachine -->|Reviewer Decision| ClosureDecision[Approve -> Closed\nReject -> In Review]

        StatusUpdate --> DBWrite[(SQLite tracker.db\nAtomic Transaction)]
        HITLFreeze --> DBWrite
        ClosureDecision --> DBWrite
        DBWrite --> AuditLog[(Append-Only Audit Trail\nSQLite Triggers Block Update/Delete)]
    end

    subgraph DualMemory [Dual Memory Architecture]
        VolatileTrace[Short-Term ReAct Trace\nVolatile In-Memory]
        PersistentDB[(Long-Term Memory\nSQLite DB)]
    end

    DirectRoute -.-> VolatileTrace
    RAGRoute -.-> VolatileTrace
    ControlPlane -.-> VolatileTrace
    ControlPlane <===> PersistentDB
```

---

## 3. The 5-Step Agent Control Plane (PDF §6)

Every interaction follows five mandatory control steps:

1. **Type-Safe Tools with Auto-Repair (`pharma_intake/tools.py`):**
   - Tool arguments are validated against Pydantic v2 models (`extra="forbid"`).
   - Auto-repair corrects common human and LLM errors: key aliasing (`lot -> batch_id`, `received_date -> date_received`), string trimming, case-folding, and batch format fixing (`lot-12345 -> LOT-12345`).
   - Irreparable errors generate structured, field-level `FieldError` responses with zero partial database writes.
2. **Dual Memory System (`pharma_intake/agent/memory.py`):**
   - **Short-Term Memory:** Volatile, in-memory Thought-Action-Observation (ReAct) trace for the current interaction session (retains up to 100 steps; flushed upon reload).
   - **Long-Term Memory:** Persistent SQLite database storing reports, status histories, and immutable audit logs across sessions.
3. **Deterministic Semantic Router (`pharma_intake/agent/router.py`):**
   - Pure, rule-based routing executed before any tool execution:
     - `Direct`: Greetings and help requests.
     - `Intake Form`: Submission of new adverse events or quality complaints.
     - `Status Manager`: Triage advancement and closure requests with reference numbers.
     - `Hybrid RAG`: SOP procedural lookups and historical batch inquiries.
4. **Human-in-the-Loop (HITL) Gate (`pharma_intake/workflow.py`):**
   - Moving from `In Review -> Closed` does **not** close the report immediately; it issues a `PENDING_HUMAN_APPROVAL` code and freezes status in `In Review`.
   - Requires a secondary human actor with the `Reviewer` role to approve or reject. Self-approval (requester == approver) is programmatically rejected.
5. **Circuit Breaker & Guardrails (`pharma_intake/agent/breaker.py`, `guardrails.py`):**
   - Tracks consecutive invalid calls by `(tool_name, sha256_argument_hash)`.
   - On the 3rd consecutive identical failure, the breaker trips to `OPEN`, halts execution, and records a `CIRCUIT_TRIPPED` entry in the audit trail.
   - Non-clinical guardrails intercept causality, treatment, and regulatory queries immediately.

---

## 4. Report Lifecycle & Workflow

The status lifecycle follows a strict state machine: `New -> In Review -> Closed`. No state skipping, backward transitions, or transitions out of `Closed` are permitted.

```mermaid
stateDiagram-v2
    [*] --> New: submit_intake_report\n(Generates REF-YYYY-NNNN)
    
    New --> In Review: Start Review\n(Operator Action)
    
    In Review --> PendingApproval: Request Closure\n(HITL Gate Triggered)
    
    state PendingApproval {
        [*] --> Frozen: Status Stays 'In Review'
        Frozen --> ReviewDecision: Second-Reviewer Evaluates
    }

    ReviewDecision --> In Review: Reject Closure\n(Returns to Active Triage)
    ReviewDecision --> Closed: Approve Closure\n(Audit Timestamped)
    
    Closed --> [*]: Terminal State\n(Immutable)
```

---

## 5. 4-Stage Hybrid RAG Pipeline

For SOP and historical report retrieval, the system uses a 4-stage pipeline designed for **zero hallucination**:

```mermaid
flowchart LR
    Query[User Query] --> GuardrailCheck{Non-Clinical\nGuardrail}
    GuardrailCheck -- Refused --> RefusalMsg[Fixed Non-Clinical Refusal]
    
    GuardrailCheck -- Passed --> Stage1[Stage 1: BM25 Lexical\nk1=1.4, b=0.75\nTop-50 Candidates]
    GuardrailCheck -- Passed --> Stage2[Stage 2: Dense Semantic\nBi-Encoder MiniLM\nTop-50 Candidates]

    Stage1 --> Stage3[Stage 3: Reciprocal Rank Fusion\nk=60\nRank-based Blending]
    Stage2 --> Stage3

    Stage3 --> Stage4[Stage 4: Cross-Encoder Rerank\nms-marco-MiniLM-L-6-v2\nThreshold >= 0.40]

    Stage4 --> Filter{Passes\nThreshold?}
    Filter -- No --> NoSources["'No sufficiently relevant sources found'"]
    Filter -- Yes --> Output[Extractive Output with Exact Chunk Citations\nTop 3-5 Citations]
```

* **Stage 1 (BM25 Lexical):** Tokenizes exact lot codes (`LOT-88392`) and clinical terms (`Anaphylaxis`) with length normalization ($b=0.75$).
* **Stage 2 (Dense Vector):** Captures semantic synonyms (`dyspnea` $\leftrightarrow$ `difficulty breathing`) using `sentence-transformers/all-MiniLM-L6-v2` (or hashing fallback).
* **Stage 3 (Reciprocal Rank Fusion):** Blends rankings using $RRF(d) = \sum_{m} \frac{1}{60 + r_m(d)}$ across the top-50 pool without score distortion.
* **Stage 4 (Cross-Encoder Reranker):** Pairs query and candidate text using `cross-encoder/ms-marco-MiniLM-L-6-v2`. Scores $< 0.40$ are dropped; top 3–5 items are retained.
* **Extractive Answer Generation (Documented Deviation):** To ensure zero hallucination, the system does not use an external LLM to generate narrative answers. It produces verbatim excerpts tied to chunk citations (`[source_id#chunk_index]`).

---

## 6. Project Directory Map

```text
capstonecasestudy/
├── README.md                               # Project documentation & operational guide
├── CLAUDE.md                               # Persistent contract & domain invariants
├── .claude/
│   ├── settings.json                       # PostToolUse governance hook configuration
│   ├── hooks/
│   │   └── log_edit.py                     # Deterministic, privacy-safe edit audit hook
│   └── skills/
│       └── pharma-intake-review/           # Governance review skill
│           ├── SKILL.md                    # Review skill definition & procedure
│           └── checklists/                 # Auditability, data-minimization, error-handling, test-coverage
├── docs/
│   ├── PLAN.md                             # Approved architectural implementation blueprint
│   ├── ACCEPTANCE.md                       # 43-item traceability acceptance matrix
│   ├── DEFENSE.md                          # Technical reflection & defense Q1-Q5
│   ├── DEMO.md                             # Scripted demonstration walkthrough
│   ├── DEMO_OUTPUT.md                      # Reproducible verification run evidence
│   └── review-evidence.md                  # Review skill execution output (PASS verdict)
├── logs/
│   └── edit_audit.log                      # Content-free tool edit log
└── pharma_intake_tracker/
    ├── app.py                              # Streamlit 4-tab user interface
    ├── pytest.ini                          # Test configuration
    ├── requirements.txt                    # Project dependencies
    ├── data/
    │   ├── tracker.db                      # SQLite operational & audit database
    │   ├── seed.py                         # Seed script for initial data
    │   ├── demo_run.py                     # Script generating docs/DEMO_OUTPUT.md
    │   └── sops/                           # Standard Operating Procedure markdown corpora
    │       ├── SOP-001_intake_handling.md
    │       ├── SOP-002_quality_complaint_triage.md
    │       └── SOP-003_adverse_event_intake.md
    ├── src/pharma_intake/
    │   ├── config.py                       # Global constants, regexes, and thresholds
    │   ├── db.py                           # SQLite connection & schema DDL
    │   ├── schemas.py                      # Pydantic models (IntakeReport, Actor, Enums)
    │   ├── errors.py                       # Context-sensitive domain exceptions & error formatting
    │   ├── refgen.py                       # Collision-resistant REF-YYYY-NNNN generator
    │   ├── repository.py                   # Atomic SQLite repository queries
    │   ├── audit.py                        # Append-only audit logger with SQLite triggers
    │   ├── workflow.py                     # Unidirectional state machine & HITL gate
    │   ├── tools.py                        # Type-safe ToolBox with auto-repair
    │   ├── agent/
    │   │   ├── assistant.py                # Agent assistant entrypoint
    │   │   ├── breaker.py                  # Circuit breaker state engine
    │   │   ├── guardrails.py               # Non-clinical safety guardrail filters
    │   │   ├── memory.py                   # Short-term volatile & long-term SQLite memory
    │   │   └── router.py                   # Pure, deterministic semantic router
    │   └── rag/
    │       ├── text.py                     # Tokenizer and text normalizer
    │       ├── chunker.py                  # 512-token, 64-overlap sliding window chunker
    │       ├── corpus.py                   # SOP and report document builder
    │       ├── bm25.py                     # Pure Python BM25 implementation
    │       ├── dense.py                    # Bi-encoder dense indexer with fallback
    │       ├── rrf.py                      # Reciprocal Rank Fusion algorithm
    │       ├── rerank.py                   # Cross-encoder re-ranking with overlap fallback
    │       ├── pipeline.py                 # 4-stage Hybrid RAG orchestrator
    │       └── prompt.py                   # Isolated prompt builder (future LLM extension)
    └── tests/                              # Comprehensive test suite (14 modules)
```

---

## 7. Governance Phases & Verification Matrix

The project strictly followed the 5 case-study governance phases:

| Phase | Description | Deliverable / Verification File |
|---|---|---|
| **Phase I** | **Persistent Guidance** | [CLAUDE.md](file:///C:/Users/MY%20PC/Downloads/Interview/AIProject/capstonecasestudy/CLAUDE.md) (Domain rules, scope limits, privacy requirements) |
| **Phase II** | **Architectural Planning** | [docs/PLAN.md](file:///C:/Users/MY%20PC/Downloads/Interview/AIProject/capstonecasestudy/docs/PLAN.md) (Pre-approved plan with signed approval line) |
| **Phase III** | **Incremental Build** | Milestones A–D and agent control plane with green test suite |
| **Phase IV** | **Specialized Review Skill** | `.claude/skills/pharma-intake-review/` and [docs/review-evidence.md](file:///C:/Users/MY%20PC/Downloads/Interview/AIProject/capstonecasestudy/docs/review-evidence.md) |
| **Phase V** | **Deterministic Governance Hook** | `.claude/hooks/log_edit.py` logging privacy-safe metadata to `logs/edit_audit.log` |

---

## 8. Quickstart & Execution Guide

### 8.1 Setup Virtual Environment
```bash
# Navigate to the application directory
cd "C:\Users\MY PC\Downloads\Interview\AIProject\capstonecasestudy\pharma_intake_tracker"

# Create and activate a Python 3.10+ virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt
```

### 8.2 Run the Streamlit Application
```bash
streamlit run app.py
```
Open your browser to `http://localhost:8501`. The UI provides 4 tabs:
* **Intake:** Submit new Product Quality Complaints or Adverse Events (with dynamic onset date rules and PII guards).
* **Dashboard:** Filter reports by category and status; initiate status transitions and approve pending closures.
* **Assistant:** Interactive conversational assistant with automatic routing across greetings, intake, status, and RAG lookups.
* **Audit:** View append-only, privacy-safe audit trails.

### 8.3 Run Automated Tests
```bash
pytest -q
```
Runs the entire test suite covering schema validations, atomic transactions, circuit breaker limits, router determinism, and RAG stage outputs.

### 8.4 Generate Demo Evidence
```bash
python data/demo_run.py
```
Executes the reproducible demonstration workflow, verifying two reports, validation rejections, status transitions, HITL approval, RAG queries, and breaker trips, writing results to `docs/DEMO_OUTPUT.md`.

