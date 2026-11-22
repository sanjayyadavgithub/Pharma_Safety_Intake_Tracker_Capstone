# Checklist: Error Handling

- [ ] Missing/invalid fields produce explicit, field-named, context-sensitive messages (e.g., AE-specific onset date wording).
- [ ] All validation errors are reported together, not one at a time.
- [ ] Batch format `^LOT-\d{5}$` is enforced; auto-repair happens only in the tool layer and is never silent about unrepairable input.
- [ ] Invalid status transitions raise a typed error (`InvalidTransition`); unknown REF handled.
- [ ] Failed writes roll back fully (report + audit in one transaction); no partial saves.
- [ ] Circuit breaker: 3rd consecutive identical invalid call trips; success or a different signature resets; open breaker blocks and audits.
- [ ] No bare `except`; no swallowed exceptions; error messages leak no description text or stack internals to the UI.
- [ ] SQL is parameterized; injection strings are handled.
- [ ] Missing model files fall back with a visible warning; empty corpus and stopword-only queries return the "no sufficiently relevant sources" answer.
- [ ] Double submit and concurrent transitions are safe (rowcount check).
