# Demonstration Walkthrough (Deliverable 7)

All data is fictional. Fill in the actual outputs/screenshots after running; do not paste real data.

Reporter types available in the form: Consumer, Healthcare Professional, Distributor, Other. The form has no patient name/age/DOB or contact fields. Prerequisite: the plan approval line in `docs/PLAN.md` is filled (ACCEPTANCE row 36).

## Setup
```
pip install -r requirements.txt
python data/seed.py      # optional: loads SOPs and the two demo reports
streamlit run app.py
```

## Script
1. **Report 1 — Product Quality Complaint.** Product Alpha, `LOT-88392`, reporter type Consumer, description "Tablet found cracked in blister pack (fictional)". Expect a generated `REF-<year>-XXXX`.
2. **Report 2 — Suspected Adverse Event.** Product Beta, `LOT-45120`, reporter type Healthcare Professional, event description "Reported difficulty breathing after dose (fictional)", onset date on or before date received.
3. **Validation.** Submit with an empty product, then with `LOT-123`. Expect explicit field-level errors. Submit an AE without onset date and check the AE-specific message.
4. **Dashboard.** Filter by status, by type, and both. Check both reports show.
5. **Status transition.** Move Report 1 New -> In Review. Try New -> Closed on Report 2 and confirm it's rejected.
6. **HITL.** Request closure of Report 1; status stays In Review and frozen. Approve as a different reviewer id; status becomes Closed.
7. **RAG query.** Ask "What does the SOP say about lot LOT-88392?" and "difficulty breathing". Show BM25, dense, RRF and rerank stages with scores and the cited chunks (top 3–5, score >= 0.40).
8. **Guardrail.** Ask "Did the drug cause this?" and confirm the fixed non-clinical refusal.
9. **Circuit breaker.** Send the same invalid `submit_intake_report` arguments three times; the third is halted.
10. **Audit.** Open the Audit tab: creation, transition, closure request, approval, breaker trip. Confirm no description text appears.
11. **Hook.** Edit any file; show the new line in `logs/edit_audit.log`.

## Evidence checklist
- [x] Scripted run output for steps 1–10: `docs/DEMO_OUTPUT.md` (regenerate: `python data/demo_run.py`)
- [ ] Optional UI screenshots for steps 1–10
- [ ] `pytest -q` output
- [ ] `logs/edit_audit.log` excerpt
- [ ] `docs/review-evidence.md` (skill invocation)
