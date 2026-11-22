import re
import sqlite3

import pytest

from conftest import count
from pharma_intake import audit, config, repository, workflow
from pharma_intake.errors import validate_model
from pharma_intake.schemas import Decision, IntakeReport, Status


def new_ref(conn, op, data):
    return repository.create_report(conn, validate_model(IntakeReport, data), op)


def full_lifecycle(conn, op, reviewer, data):
    ref = new_ref(conn, op, data)
    workflow.request_transition(conn, ref, Status.IN_REVIEW, op)
    workflow.request_transition(conn, ref, Status.CLOSED, op)
    workflow.review_closure(conn, ref, Decision.REJECT, reviewer)
    workflow.request_transition(conn, ref, Status.CLOSED, op)
    workflow.review_closure(conn, ref, Decision.APPROVE, reviewer)
    return ref


def test_full_history_in_order(conn, op, reviewer, payload):
    ref = full_lifecycle(conn, op, reviewer, payload())
    assert [r["action"] for r in audit.list_audit(conn, ref)] == [
        "REPORT_CREATED",
        "STATUS_CHANGED",
        "CLOSURE_REQUESTED",
        "CLOSURE_REJECTED",
        "CLOSURE_REQUESTED",
        "CLOSURE_APPROVED",
    ]
    ids = [r["id"] for r in audit.list_audit(conn)]
    assert ids == sorted(ids)


def test_timestamps_are_utc_iso(conn, op, payload):
    new_ref(conn, op, payload())
    ts = audit.list_audit(conn)[0]["ts"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}\+00:00", ts)


def test_audit_columns_are_whitelisted(conn):
    cols = [r[1] for r in conn.execute("PRAGMA table_info(audit)")]
    assert cols == ["id", "ts", "action", "ref_id", "actor_id", "actor_role", "from_status", "to_status"]
    assert tuple(cols) == audit.COLUMNS


def test_no_description_text_in_audit(conn, op, reviewer, payload):
    secret = "SECRET-DESCRIPTION-TEXT cracked blister"
    full_lifecycle(conn, op, reviewer, payload(description=secret))
    dump = " ".join(str(tuple(r)) for r in conn.execute("SELECT * FROM audit"))
    assert "SECRET-DESCRIPTION-TEXT" not in dump and "cracked" not in dump


def test_actor_is_synthetic_only(conn, op, payload):
    new_ref(conn, op, payload())
    row = audit.list_audit(conn)[0]
    assert row["actor_id"] == "op-001" and row["actor_role"] == "operator"


def test_audit_update_and_delete_blocked(conn, op, payload):
    new_ref(conn, op, payload())
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE audit SET action = 'STATUS_CHANGED'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM audit")
    assert count(conn, "audit") == 1


def test_no_update_or_delete_api():
    public = {n for n in dir(audit) if not n.startswith("_")}
    assert not {n for n in public if n.startswith(("update", "delete", "remove", "clear"))}


def test_unknown_action_rejected(conn, op):
    with pytest.raises(ValueError):
        audit.record(conn, "MADE_UP", op)
    assert set(config.AUDIT_ACTIONS) >= {"REPORT_CREATED", "CIRCUIT_TRIPPED"}
