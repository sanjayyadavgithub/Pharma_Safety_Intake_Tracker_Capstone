# Checklist: Auditability

- [ ] Every create, status change, closure request, approval, rejection and breaker trip writes an audit row.
- [ ] Audit rows have UTC timestamps, are ordered, and are written in the same transaction as the change.
- [ ] Audit table is append-only: SQLite triggers block UPDATE and DELETE; no update/delete API exists.
- [ ] Lifecycle is exactly New -> In Review -> Closed; no skips, no backward moves, nothing out of Closed.
- [ ] In Review -> Closed creates a pending closure request; status stays frozen until a reviewer approval is recorded.
- [ ] Reviewer differs from requester (self-approval blocked); reviewer id and decision are in the audit trail.
- [ ] Long-term memory (reports, transitions, audit) persists in SQLite; ReAct trace is volatile only.
- [ ] RAG answers carry source/chunk citations.
- [ ] PostToolUse hook is registered in `.claude/settings.json` and logs edit events deterministically, without content.
