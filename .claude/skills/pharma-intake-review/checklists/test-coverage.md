# Checklist: Test Coverage

- [ ] Every row of `docs/ACCEPTANCE.md` has a test or artifact; new behavior adds a test.
- [ ] Schema tests: each mandatory field, both categories, AE-only fields, lot-regex valid/invalid cases, date rules, PII patterns.
- [ ] Storage tests: persistence across reopen, rollback on failed audit write, UNIQUE/FK enforcement, audit immutability.
- [ ] Workflow tests: all 9 transition pairs, HITL freeze, approve/reject, self-approval blocked.
- [ ] Circuit breaker tests: 2 allowed, 3rd trips, resets, blocked while open.
- [ ] Router tests: 4 routes, determinism, routing before any tool call.
- [ ] Guardrail tests: causality, treatment and reportability prompts refused without tool/RAG calls.
- [ ] RAG tests: BM25 params and exact-match, chunking 512/64, dense synonym match, RRF hand-computed example, rerank threshold 0.40 and top 3–5, no-result fallback.
- [ ] Hook test: payload with fake description yields a log line without it.
- [ ] Offline guard: socket connect is blocked during the full-flow test.
- [ ] Tests use temp DBs and fallback models; no network, no real data; `pytest -q` is green.
