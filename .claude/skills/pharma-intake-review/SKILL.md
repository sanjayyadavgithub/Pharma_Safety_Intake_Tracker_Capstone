---
name: pharma-intake-review
description: Use when reviewing code, schemas, audit logic, or tests in the Pharma Safety Intake & Triage Tracker. Checks data minimization, error handling, auditability, and test coverage against the project's non-clinical, synthetic-data-only contract.
---

# Pharma Intake Review

Review the changed (or specified) files against the four checklists below, using the contract in `CLAUDE.md`.

## Procedure
1. Identify the files in scope (`git diff`, or the paths given).
2. Work through each checklist in `checklists/`:
   - `data-minimization.md`
   - `error-handling.md`
   - `auditability.md`
   - `test-coverage.md`
3. Also confirm the scope boundary: no causality, treatment, reportability or clinical/regulatory logic; no network or external API use.
4. Report findings, most severe first.

## Output format
For each finding: `file:line`, checklist name, severity (Blocker / Major / Minor), the issue, and a concrete fix. End with a PASS/FAIL per checklist and an overall verdict. Never quote real or sensitive-looking content; refer to field names instead.

Save the result to `docs/review-evidence.md` as proof of invocation.
