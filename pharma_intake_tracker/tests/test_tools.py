import pytest

from conftest import count
from pharma_intake import audit
from pharma_intake.errors import PharmaError
from pharma_intake.schemas import Actor, Role
from pharma_intake.tools import ToolBox, repair_args


def actions(tools: ToolBox) -> list[str]:
    return [r["action"] for r in tools.get_audit()]


# --- step 1: validation, auto-repair, structured errors -----------------------------
def test_valid_submission(tools, conn, payload):
    res = tools.submit_intake_report(payload())
    assert res.ok and res.code == "OK" and res.data["ref_id"].startswith("REF-")
    assert res.repairs == [] and count(conn, "reports") == 1


def test_invalid_submission_returns_structured_errors_and_writes_nothing(tools, conn, payload):
    res = tools.submit_intake_report(payload(product_name="", batch_id="LOT-123"))
    assert not res.ok and res.code == "VALIDATION_ERROR"
    assert {e["field"] for e in res.errors} == {"product_name", "batch_id"}
    assert count(conn, "reports") == 0 and count(conn, "audit") == 0


def test_typo_keys_and_lot_are_repaired_and_reported(tools, conn, payload):
    data = payload()
    raw = {
        "Category": data["category"],
        "Product Name": data["product_name"],
        "lot": "lot-12345",
        "date_received": data["date_received"],
        "reporter": "consumer",
        "prodcut_name_": None,
        "description": data["description"],
    }
    del raw["prodcut_name_"]
    res = tools.submit_intake_report(raw)
    assert res.ok, res.message
    assert conn.execute("SELECT batch_id FROM reports").fetchone()[0] == "LOT-12345"
    joined = " ".join(res.repairs)
    assert "'lot' to 'batch_id'" in joined and "batch_id normalised to LOT-12345" in joined
    assert "reporter_type normalised to 'Consumer'" in joined


def test_difflib_key_repair(tools, payload):
    data = payload()
    data["descripton"] = data.pop("description")
    res = tools.submit_intake_report(data)
    assert res.ok and any("'descripton' to 'description'" in r for r in res.repairs)


def test_category_shorthand_repair(tools, ae_payload):
    assert tools.submit_intake_report(ae_payload(category="ae")).ok


def test_unrepairable_batch_is_not_silently_fixed(tools, conn, payload):
    res = tools.submit_intake_report(payload(batch_id="LOT-1234"))
    assert not res.ok and any(e["field"] == "batch_id" for e in res.errors)
    assert count(conn, "reports") == 0


def test_unknown_field_rejected_without_partial_write(tools, conn, payload):
    res = tools.submit_intake_report(payload(zzz_unknown_thing="x"))
    assert not res.ok and any("not an accepted field" in e["message"] for e in res.errors)
    assert count(conn, "reports") == 0


@pytest.mark.parametrize("bad", ["not a dict", None, ["a"], 42])
def test_non_object_arguments_rejected(tools, bad):
    res = tools.submit_intake_report(bad)
    assert res.code == "VALIDATION_ERROR" and res.errors[0]["field"] == "arguments"


def test_validation_messages_never_echo_description(tools):
    res = tools.submit_intake_report(
        {"category": "Product Quality Complaint", "description": "reach me at jane.doe@example.com"}
    )
    assert "jane" not in res.message and all("jane" not in e["message"] for e in res.errors)


def test_repair_args_does_not_overwrite_existing_key():
    out, repairs = repair_args({"lot": "LOT-11111", "batch_id": "LOT-22222"}, {"batch_id"})
    assert out["batch_id"] == "LOT-22222" and "lot" in out  # ambiguous alias is left to fail validation
    assert repairs == []


# --- update_status / review_closure ---------------------------------------------------
def test_update_status_with_repairs(tools, payload):
    ref = tools.submit_intake_report(payload()).data["ref_id"]
    res = tools.update_status({"Ref": ref.lower(), "status": "in review"})
    assert res.ok and res.data["status"] == "In Review"
    assert any("to_status normalised" in r for r in res.repairs)


def test_update_status_domain_errors(tools, payload):
    ref = tools.submit_intake_report(payload()).data["ref_id"]
    skip = tools.update_status({"ref_id": ref, "to_status": "Closed"})
    assert skip.code == "DOMAIN_ERROR" and "Invalid status transition" in skip.message
    missing = tools.update_status({"ref_id": "REF-2026-9999", "to_status": "In Review"})
    assert missing.code == "DOMAIN_ERROR" and "No report found" in missing.message
    bad_ref = tools.update_status({"ref_id": "REF-26-1", "to_status": "In Review"})
    assert bad_ref.code == "VALIDATION_ERROR"


def test_hitl_gate_via_tools(conn, op, reviewer, payload):
    operator = ToolBox(conn, op)
    rev = ToolBox(conn, reviewer)
    ref = operator.submit_intake_report(payload()).data["ref_id"]
    operator.update_status({"ref_id": ref, "to_status": "In Review"})
    pending = operator.update_status({"ref_id": ref, "to_status": "Closed"})
    assert pending.ok and pending.code == "PENDING_HUMAN_APPROVAL" and pending.data["status"] == "In Review"
    assert operator.review_closure({"ref_id": ref, "decision": "approve"}).code == "DOMAIN_ERROR"
    approved = rev.review_closure({"ref_id": ref, "decision": "Approve"})
    assert approved.ok and approved.data["status"] == "Closed"


def test_review_closure_reject(conn, op, reviewer, payload):
    operator, rev = ToolBox(conn, op), ToolBox(conn, reviewer)
    ref = operator.submit_intake_report(payload()).data["ref_id"]
    operator.update_status({"ref_id": ref, "to_status": "In Review"})
    operator.update_status({"ref_id": ref, "to_status": "Closed"})
    res = rev.review_closure({"ref_id": ref, "decision": "reject"})
    assert res.ok and res.data["status"] == "In Review"


# --- step 5 through the tool layer -------------------------------------------------------
def test_circuit_breaker_trips_on_third_identical_invalid_call(tools, conn):
    bad = {"category": "Product Quality Complaint", "batch_id": "LOT-1"}
    codes = [tools.submit_intake_report(dict(bad)).code for _ in range(3)]
    assert codes == ["VALIDATION_ERROR", "VALIDATION_ERROR", "CIRCUIT_TRIPPED"]
    assert actions(tools).count("CIRCUIT_TRIPPED") == 1
    assert count(conn, "reports") == 0


def test_open_breaker_blocks_and_audits(tools, payload):
    bad = {"batch_id": "nope"}
    for _ in range(3):
        tools.submit_intake_report(dict(bad))
    blocked = tools.submit_intake_report(payload())  # even a valid call is halted
    assert blocked.code == "CIRCUIT_OPEN" and not blocked.ok
    assert "CIRCUIT_BLOCKED" in actions(tools)
    other = tools.update_status({"ref_id": "REF-2026-0001", "to_status": "In Review"})
    assert other.code == "DOMAIN_ERROR"  # other tools are not halted


def test_different_arguments_reset_via_tools(tools):
    for args in ({"x": 1}, {"x": 1}, {"x": 2}, {"x": 2}):
        assert tools.submit_intake_report(args).code == "VALIDATION_ERROR"
    assert "CIRCUIT_TRIPPED" not in actions(tools)


def test_success_resets_via_tools(tools, payload):
    bad = {"x": 1}
    tools.submit_intake_report(dict(bad))
    tools.submit_intake_report(dict(bad))
    assert tools.submit_intake_report(payload()).ok
    assert tools.submit_intake_report(dict(bad)).code == "VALIDATION_ERROR"
    assert "CIRCUIT_TRIPPED" not in actions(tools)


def test_domain_errors_do_not_count_as_invalid_arguments(tools):
    for _ in range(5):
        res = tools.update_status({"ref_id": "REF-2026-9999", "to_status": "In Review"})
        assert res.code == "DOMAIN_ERROR"
    assert "CIRCUIT_TRIPPED" not in actions(tools)


def test_reset_requires_reviewer(conn, op, reviewer, payload):
    operator = ToolBox(conn, op)
    for _ in range(3):
        operator.submit_intake_report({"x": 1})
    with pytest.raises(PharmaError):
        operator.reset_breaker()
    ToolBox(conn, reviewer, operator.breaker).reset_breaker()
    assert operator.submit_intake_report(payload()).ok


def test_breaker_state_keeps_no_argument_text(tools):
    tools.submit_intake_report({"description": "SECRET-TEXT"})
    assert "SECRET-TEXT" not in repr(vars(tools.breaker))


def test_audit_from_tools_has_no_description(tools, payload):
    tools.submit_intake_report(payload(description="UNIQUE-DESCRIPTION-MARKER"))
    assert "UNIQUE-DESCRIPTION-MARKER" not in str(audit.list_audit(tools.conn))


def test_storage_errors_are_masked_and_leave_no_partial_write(tools, conn, payload, monkeypatch):
    import sqlite3

    from pharma_intake import repository

    def boom(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked: INSERT INTO reports VALUES (SECRET-TEXT)")

    monkeypatch.setattr(repository, "create_report", boom)
    res = tools.submit_intake_report(payload())
    assert not res.ok and res.code == "DOMAIN_ERROR"
    assert "SECRET-TEXT" not in res.message and "INSERT" not in res.message
    assert count(conn, "reports") == 0
