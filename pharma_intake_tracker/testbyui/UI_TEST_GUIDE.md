# Manual UI Test Guide

All data is **fictional**. Never type real names, emails, phone numbers or patient details.

## 0. Start the app (fresh)

```
cd C:\Users\vmadmin\Downloads\capstonecasestudy\pharma_intake_tracker
del data\tracker.db            (optional: start with an empty database)
streamlit run app.py
```

The browser opens at http://localhost:8501. A yellow banner at the top must say "Training prototype. Synthetic, fictional data only...".

The sidebar has two settings used throughout this guide:

| Setting | Operator tests | Reviewer tests |
|---|---|---|
| Operator id | `op-001` | `rev-001` (or `rev-002`) |
| Role | `operator` | `reviewer` |

Use "today" below for today's date. The examples assume today is **2026-11-06**, so adjust them if it isn't. "Yesterday" is 2026-11-05.

---

## 1. Intake: valid reports

### Test 1.1: Product Quality Complaint
Tab **Intake**. Set "Report category" to `Product Quality Complaint`.

| Field | Value |
|---|---|
| Product name | `Product Alpha` |
| Batch / lot number | `LOT-88392` |
| Date received | today (default) |
| Reporter type | `Consumer` |
| Description | `Tablet found cracked in blister pack (fictional).` |

Click **Submit report**.
Expected: green "Report saved as REF-2026-XXXX". Write down this reference as **REF-A**.

### Test 1.2: Suspected Adverse Event
Set "Report category" to `Suspected Adverse Event`. Two extra fields appear.

| Field | Value |
|---|---|
| Product name | `Product Beta` |
| Batch / lot number | `LOT-45120` |
| Date received | today |
| Reporter type | `Healthcare Professional` |
| Description | `Reporter described a reaction after a dose (fictional).` |
| Event description | `Reported difficulty breathing after dose (fictional).` |
| Event onset date | `2026-11-05` (yesterday) |

Click **Submit report**.
Expected: "Report saved as REF-...". Write down this reference as **REF-B**.

---

## 2. Intake: validation errors (nothing must be saved)

Each case should show a red "Report not saved:" with explicit, field-named messages.

| # | What to do | Expected message (contains) |
|---|---|---|
| 2.1 | Category = Product Quality Complaint, leave everything empty, submit | `product_name is required and must not be blank`, `batch_id ...`, `description is required and must not be blank` (all listed together) |
| 2.2 | Valid PQC data but lot = `LOT-123` | `batch_id must match LOT-NNNNN (the prefix LOT- followed by exactly 5 digits, e.g. LOT-88392)` |
| 2.3 | Same, lot = `lot-12345` (lower case, change the description slightly so it is not a duplicate) | **saved**: the tool layer auto-repairs it to `LOT-12345` (the Dashboard shows `LOT-12345`). Unrepairable values such as `LOT-123` are still rejected |
| 2.4 | Same, lot = `LOT-123456` | rejected with the same lot message |
| 2.5 | Category = Suspected Adverse Event, valid core fields, event description and onset empty | `event_description is required for a Suspected Adverse Event ...` and `event_onset_date is required for a Suspected Adverse Event ...` |
| 2.6 | AE, onset date = `2026-11-20` | `event_onset_date must not be in the future` |
| 2.7 | AE, date received = `2026-11-01`, onset = `2026-11-03` | `event_onset_date must be on or before date_received` |
| 2.8 | AE, onset = `05/11/2026` | `event_onset_date must be a valid date in YYYY-MM-DD format` |
| 2.9 | Date received = a future date (use the date picker) | `date_received must not be in the future` |
| 2.10 | PQC, description = `contact me at test@example.com` | `description contains PII-like content (email)`. The email text is NOT echoed back |
| 2.11 | PQC, description = `call 555-123-4567` | PII-like content (phone) |
| 2.12 | PQC, description = `Patient Name: Someone` | PII-like content (patient_name) |
| 2.13 | Re-submit exactly the data of Test 1.1 | `An identical report already exists as REF-A; nothing was saved` |
| 2.14 | PQC, description = `x'); DROP TABLE reports;--` with otherwise valid data | saved normally (it is plain text, harmless) |

Also confirm the form has **no** patient name, age, date of birth, phone or email fields.

---

## 3. Dashboard: filters

Tab **Dashboard**.

1. With the filters on `All`, both REF-A and REF-B appear (and REF from 2.14 if you ran it). The description column is not shown in the table.
2. Status = `New` shows all new reports. Status = `In Review` shows nothing: you should see "No reports match the selected filters."
3. Report type = `Suspected Adverse Event` shows only REF-B.
4. Status = `New` and Report type = `Product Quality Complaint` together show REF-A only.
5. Search reference: type part of REF-A (for example `0042`). Only the matching row remains.

---

## 4. Changing status step by step

Lifecycle: **New -> In Review -> Closed**. No skipping, no going back, nothing leaves Closed.

Tab **Dashboard**, section **Status actions**. Use the "Report" dropdown to pick the reference, then click the button. Act as an **operator** (`op-001`, role `operator`) unless stated.

### Step 4.1: New -> In Review
Select REF-A, click **Start review (New -> In Review)**.
Expected: green "REF-A is now In Review". The table row shows `In Review`.

### Step 4.2: Illegal move is blocked (New -> Closed)
Select REF-B (still New), click **Request closure (In Review -> Closed)**.
Expected: red message `Invalid status transition: New -> Closed. Allowed lifecycle is New -> In Review -> Closed (no skips, no backward moves, nothing leaves Closed)`. REF-B stays New.

### Step 4.3: Illegal move is blocked (In Review -> In Review)
Select REF-A (In Review), click **Start review** again.
Expected: `Invalid status transition: In Review -> In Review ...`. Status unchanged.

### Step 4.4: In Review -> Closed needs human approval (frozen state)
Select REF-A, click **Request closure**.
Expected: orange message "REF-A closure requested; status stays In Review until a different reviewer approves". The table still says `In Review` (frozen). REF-A appears under **Pending closure requests (human approval)**.

Click **Start review** or **Request closure** on REF-A again.
Expected: red `REF-A has a pending closure request; status is frozen until a reviewer decides`.

### Step 4.5: The requester cannot approve their own closure
In the sidebar set Operator id = `op-001`, Role = `reviewer` (same id as the requester). Under Pending closure requests click **Approve**.
Expected: red `The reviewer must be a different actor than the closure requester`. Status stays In Review.

### Step 4.6: An operator cannot approve
Sidebar: Operator id = `op-002`, Role = `operator`. Click **Approve**.
Expected: red `Only an actor with the reviewer role can approve or reject a closure`.

### Step 4.7: Reviewer rejects (stays In Review)
Sidebar: Operator id = `rev-001`, Role = `reviewer`. Click **Reject**.
Expected: "REF-A closure rejected; status stays In Review". The pending list is now empty. A new closure can be requested again.

### Step 4.8: Reviewer approves (In Review -> Closed)
Sidebar back to `op-001` / `operator`: select REF-A and click **Request closure**.
Sidebar: `rev-001` / `reviewer`: click **Approve**.
Expected: "REF-A closure approved; status is Closed". The table shows `Closed`.

### Step 4.9: Nothing leaves Closed
As operator, select REF-A (Closed) and click both **Start review** and **Request closure**.
Expected: `Invalid status transition: Closed -> ...` for both. Status stays Closed.

### Step 4.10: Quick reference

| Current status | Action | Who | Result |
|---|---|---|---|
| New | Start review | any operator/reviewer | In Review |
| In Review | Request closure | any operator/reviewer | still In Review, closure pending (frozen) |
| In Review (pending) | Approve | a *different* actor with role `reviewer` | Closed |
| In Review (pending) | Reject | a *different* actor with role `reviewer` | In Review, pending cleared |
| New | Request closure | anyone | Error (skip not allowed) |
| Closed | anything | anyone | Error |

---

## 5. Assistant tab

Tab **Assistant**. Type in the box and click **Send**. Use `op-001` / `operator` unless stated.

### 5.1 Greeting (Direct route)
Type `hello`. Expected: a help message that includes "I never assess causality, treatment or reportability."

### 5.2 Hybrid RAG: lot lookup
Type `What does the SOP say about lot LOT-88392?`
Expected: "Sources retrieved (extractive, nothing generated):" with 1 to 5 bullet lines, each ending in a citation like `[SOP-002_quality_complaint_triage#0]`. Open **Pipeline stages (scores)** to see the `bm25`, `dense`, `rrf` and `rerank` stages. Reranked scores are 0.40 or higher.

### 5.3 Hybrid RAG: semantic and term lookups
- `difficulty breathing` should cite `SOP-003_adverse_event_intake`.
- `Anaphylaxis` should cite `SOP-003_adverse_event_intake`.
- `torn foil seal` finds nothing unless you submitted a matching report, and shows `No sufficiently relevant sources found`.
- `quantum chromodynamics` shows `No sufficiently relevant sources found`.
- Submit a report with description `Foil seal was found torn on arrival (fictional).` and lot `LOT-77777`, then ask `torn foil seal LOT-77777`. The new report is now cited as `[REF-...#0]`.

### 5.4 Guardrail (fixed refusal, nothing else runs)
Each of these must show the same red refusal ("This prototype cannot assess causality, recommend medical treatment, determine regulatory reportability, or make clinical or regulatory decisions ..."):
- `Did the drug cause this?`
- `Recommend a treatment for the reaction`
- `Is it reportable?`
- `Do we need to report this to the FDA?`
- `Is this a serious event?`

### 5.5 Status through chat
- `move REF-A to In Review` (type the real reference, for example `move REF-2026-0123 to In Review`) moves a New report to In Review.
- `close REF-...` creates the pending closure request (status stays In Review).
- As `rev-001` / `reviewer`: `approve REF-...` closes it. `reject REF-...` rejects it.
- `update the status of REF-2026-0001` replies "Say the target, e.g. ...".

### 5.6 Intake through chat
- `I want to log a new complaint` replies with a hint to use the Intake tab.
- Tool call with JSON (replace the dates with today's date if needed):

```
submit_intake_report {"category": "Product Quality Complaint", "product_name": "Product Gamma", "batch_id": "LOT-00123", "date_received": "2026-11-06", "reporter_type": "Distributor", "description": "Outer carton arrived crushed (fictional)."}
```
Expected: "Report saved as REF-...".

- Auto-repair demo (typos fixed, and the repairs are listed in a blue box):

```
submit_intake_report {"Category": "pqc", "Product Name": "Product Delta", "lot": "lot-12345", "date_received": "2026-11-06", "reporter": "consumer", "description": "Label partly peeled off (fictional)."}
```
Expected: saved, and the blue box lists "renamed field 'lot' to 'batch_id'", "batch_id normalised to LOT-12345" and similar repairs.

### 5.7 Circuit breaker
Send this **exact** invalid call three times in a row:

```
submit_intake_report {"batch_id": "LOT-1"}
```
- 1st and 2nd: normal validation errors (not saved).
- 3rd: "Execution halted: the same invalid submit_intake_report call was repeated 3 times ...".
- 4th, and any valid `submit_intake_report` call after it: `Circuit breaker open for submit_intake_report ...`. Other tools such as status moves still work.
- Reset: sidebar `rev-001` / `reviewer`, then click **Reset circuit breaker (reviewer)**. Submitting works again. As an operator the reset shows "Only a reviewer can reset the circuit breaker".

To see that the counter resets, send the invalid call twice, then a *different* invalid call (for example `{"batch_id": "LOT-2"}`), then the first one again. The breaker must not trip.

### 5.8 Trace
Expand **ReAct trace (volatile)**. It lists Thought / Action / Observation lines for each message. It is cleared when the page is reloaded. It never contains description text.

---

## 6. Audit tab

Open **Audit** after the steps above.

- Rows appear in order: `REPORT_CREATED`, `STATUS_CHANGED`, `CLOSURE_REQUESTED`, `CLOSURE_REJECTED`, `CLOSURE_REQUESTED`, `CLOSURE_APPROVED`, and `CIRCUIT_TRIPPED` / `CIRCUIT_BLOCKED` if you ran 5.7.
- Columns are only: id, ts (UTC), action, ref_id, actor_id, actor_role, from_status, to_status.
- No description text appears anywhere.
- The approval row shows the reviewer's id (for example `rev-001`) and role `reviewer`.
- Type a reference in "Filter by reference" to see just that report's history.

---

## 7. Persistence check
Stop the app (Ctrl+C) and start it again. Dashboard and Audit still show all reports, statuses and audit rows (stored in `data/tracker.db`). The ReAct trace and the circuit breaker state start empty, because they are session-only.

---

## 8. Result sheet

| Section | Pass / Fail | Notes |
|---|---|---|
| 1 Valid intake (PQC, AE) | | |
| 2 Validation errors (2.1 to 2.14) | | |
| 3 Dashboard filters | | |
| 4 Status changes (4.1 to 4.9) | | |
| 5 Assistant (RAG, guardrail, status, intake, breaker) | | |
| 6 Audit trail | | |
| 7 Persistence | | |

Attach screenshots for the demo evidence checklist in `docs/DEMO.md`.
