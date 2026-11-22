# Checklist: Data Minimization

- [ ] No fields soliciting patient name, age, DOB, address, contact details, or medical history.
- [ ] Pydantic models use `extra="forbid"`; unknown fields are rejected.
- [ ] Free text is screened for PII patterns (email, phone, SSN-like, "patient name:").
- [ ] Fixtures, seeds, docs and tests use obviously fictional values only.
- [ ] Audit rows contain only: UTC timestamp, action, ref_id, synthetic actor id/role, from/to status.
- [ ] Description text never appears in audit rows, logs, hook output, error messages or exceptions.
- [ ] Hook log records only `ts`, `tool_name`, `file_path`, `session_id`.
- [ ] No data leaves the machine: no network calls, external APIs, telemetry, or cloud SDKs.
- [ ] No clinical output: no causality, treatment advice, or reportability decisions.
