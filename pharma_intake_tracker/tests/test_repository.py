import re
import sqlite3
from datetime import date

import pytest

from conftest import count
from pharma_intake import audit, config, db, refgen, repository
from pharma_intake.errors import (
    ConcurrentModification,
    DuplicateSubmission,
    IntakeValidationError,
    ReferenceGenerationError,
    ReportNotFound,
    validate_model,
)
from pharma_intake.schemas import IntakeReport, Status


def make(payload_dict) -> IntakeReport:
    return validate_model(IntakeReport, payload_dict)


# --- refgen ---------------------------------------------------------------
def test_ref_format_and_year():
    ref = refgen.new_ref()
    assert re.fullmatch(config.REF_PATTERN, ref)
    assert ref.startswith(f"REF-{date.today().year}-")
    assert refgen.new_ref(2026, rand=lambda n: 7) == "REF-2026-0007"


def test_500_references_are_unique(conn, op, payload):
    refs = {
        repository.create_report(conn, make(payload(description=f"Fictional complaint number {i}")), op)
        for i in range(500)
    }
    assert len(refs) == 500 and count(conn, "reports") == 500


def test_collision_retry(conn, op, payload):
    sequence = iter(["REF-2026-0001", "REF-2026-0001", "REF-2026-0002"])
    first = repository.create_report(conn, make(payload(description="one")), op, lambda: next(sequence))
    second = repository.create_report(conn, make(payload(description="two")), op, lambda: next(sequence))
    assert (first, second) == ("REF-2026-0001", "REF-2026-0002")


def test_ref_exhaustion_raises(conn, op, payload):
    repository.create_report(conn, make(payload(description="one")), op, lambda: "REF-2026-0001")
    with pytest.raises(ReferenceGenerationError):
        repository.create_report(conn, make(payload(description="two")), op, lambda: "REF-2026-0001")
    assert count(conn, "reports") == 1


def test_db_unique_and_check_on_ref(conn, op, payload):
    ref = repository.create_report(conn, make(payload()), op)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO reports (ref_id, category, product_name, batch_id, date_received, reporter_type, "
            "description, status, fingerprint, created_at) VALUES (?, 'Product Quality Complaint', 'p', "
            "'LOT-00001', '2026-01-01', 'Consumer', 'd', 'New', 'other-fp', 'now')",
            (ref,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO reports (ref_id, category, product_name, batch_id, date_received, reporter_type, "
            "description, status, fingerprint, created_at) VALUES ('bad-ref', 'Product Quality Complaint', "
            "'p', 'LOT-00001', '2026-01-01', 'Consumer', 'd', 'New', 'fp2', 'now')"
        )


# --- storage integrity ---------------------------------------------------------
def test_core_fields_persisted_and_read_back(conn, op, payload):
    data = payload()
    ref = repository.create_report(conn, make(data), op)
    row = repository.get_report(conn, ref)
    assert row["category"] == data["category"]
    assert row["product_name"] == data["product_name"]
    assert row["batch_id"] == data["batch_id"]
    assert row["date_received"] == data["date_received"]
    assert row["reporter_type"] == data["reporter_type"]
    assert row["description"] == data["description"]
    assert row["status"] == "New"
    assert row["event_description"] is None and row["event_onset_date"] is None


def test_ae_fields_persisted(conn, op, ae_payload):
    data = ae_payload()
    row = repository.get_report(conn, repository.create_report(conn, make(data), op))
    assert row["event_description"] == data["event_description"]
    assert row["event_onset_date"] == data["event_onset_date"]


def test_persistence_across_restart(tmp_path, op, payload):
    path = tmp_path / "persist.db"
    first = db.connect(path)
    ref = repository.create_report(first, make(payload()), op)
    first.close()
    second = db.connect(path)
    assert repository.get_report(second, ref)["batch_id"] == "LOT-88392"
    assert [r["action"] for r in audit.list_audit(second, ref)] == ["REPORT_CREATED"]
    second.close()


def test_report_and_audit_written_in_one_transaction(conn, op, payload):
    ref = repository.create_report(conn, make(payload()), op)
    rows = audit.list_audit(conn, ref)
    assert [(r["action"], r["from_status"], r["to_status"]) for r in rows] == [
        ("REPORT_CREATED", None, "New")
    ]


def test_failed_audit_write_rolls_back_report(conn, op, payload, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(audit, "record", boom)
    with pytest.raises(RuntimeError):
        repository.create_report(conn, make(payload()), op)
    assert count(conn, "reports") == 0 and count(conn, "audit") == 0


def test_double_submit_creates_one_report(conn, op, payload):
    ref = repository.create_report(conn, make(payload()), op)
    with pytest.raises(DuplicateSubmission) as exc:
        repository.create_report(conn, make(payload()), op)
    assert ref in str(exc.value)
    assert count(conn, "reports") == 1 and count(conn, "audit") == 1


def test_fingerprint_is_hash_not_text(conn, op, payload):
    repository.create_report(conn, make(payload()), op)
    fp = conn.execute("SELECT fingerprint FROM reports").fetchone()[0]
    assert re.fullmatch(r"[0-9a-f]{64}", fp)


def test_unknown_ref(conn):
    with pytest.raises(ReportNotFound):
        repository.get_report(conn, "REF-2026-9999")


def test_foreign_keys_enforced(conn, op):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO audit (ts, action, ref_id, actor_id, actor_role) "
            "VALUES ('t', 'STATUS_CHANGED', 'REF-2026-0000', 'op-001', 'operator')"
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO closure_requests (ref_id, requested_by, requested_at) "
            "VALUES ('REF-2026-0000', 'op-001', 't')"
        )


def test_sql_injection_strings_are_inert(conn, op, payload):
    evil = "x'); DROP TABLE reports;--"
    ref = repository.create_report(conn, make(payload(product_name=evil, description=evil)), op)
    assert repository.get_report(conn, ref)["product_name"] == evil
    assert repository.list_reports(conn, search="' OR 1=1 --") == []
    assert count(conn, "reports") == 1


def test_set_status_is_optimistic(conn, op, payload):
    ref = repository.create_report(conn, make(payload()), op)
    with pytest.raises(ConcurrentModification):
        repository.set_status(conn, ref, Status.IN_REVIEW, Status.CLOSED)  # stale expectation
    repository.set_status(conn, ref, Status.NEW, Status.IN_REVIEW)
    with pytest.raises(ConcurrentModification):
        repository.set_status(conn, ref, Status.NEW, Status.IN_REVIEW)  # second writer loses


# --- dashboard queries ------------------------------------------------------------
@pytest.fixture
def populated(conn, op, payload, ae_payload):
    pqc = repository.create_report(conn, make(payload()), op)
    ae = repository.create_report(conn, make(ae_payload()), op)
    repository.set_status(conn, ae, Status.NEW, Status.IN_REVIEW)
    conn.commit()
    return pqc, ae


def test_filter_combinations(conn, populated):
    pqc, ae = populated
    assert {r["ref_id"] for r in repository.list_reports(conn)} == {pqc, ae}
    assert [r["ref_id"] for r in repository.list_reports(conn, status="New")] == [pqc]
    assert [r["ref_id"] for r in repository.list_reports(conn, category="Suspected Adverse Event")] == [ae]
    assert [r["ref_id"] for r in repository.list_reports(conn, "In Review", "Suspected Adverse Event")] == [ae]
    assert repository.list_reports(conn, "Closed", "Suspected Adverse Event") == []
    assert repository.list_reports(conn, "New", "Suspected Adverse Event") == []


def test_search_by_reference(conn, populated):
    pqc, _ = populated
    assert [r["ref_id"] for r in repository.list_reports(conn, search=pqc.lower())] == [pqc]


def test_invalid_filter_values_rejected(conn):
    with pytest.raises(ValueError):
        repository.list_reports(conn, status="Archived")
    with pytest.raises(ValueError):
        repository.list_reports(conn, category="Other")
