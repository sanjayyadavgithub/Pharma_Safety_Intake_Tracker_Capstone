import sys

import pytest
from streamlit.testing.v1 import AppTest

from conftest import PROJECT_ROOT, count
from pharma_intake import audit, db

sys.path.insert(0, str(PROJECT_ROOT / "data"))
import seed  # noqa: E402

APP = str(PROJECT_ROOT / "app.py")


@pytest.fixture
def app(tmp_path, monkeypatch):
    path = tmp_path / "ui.db"
    monkeypatch.setenv("PHARMA_DB_PATH", str(path))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at, path


def by_label(elements, label):
    return next(e for e in elements if e.label == label)


def test_app_starts_with_four_tabs_and_disclaimer(app):
    at, _ = app
    assert not at.exception
    assert [t.label for t in at.tabs] == ["Intake", "Dashboard", "Assistant", "Audit"]
    assert "Synthetic, fictional data only" in at.warning[0].value


def test_intake_form_has_no_patient_or_contact_fields(app):
    at, _ = app
    labels = " ".join(w.label.lower() for w in [*at.text_input, *at.text_area, *at.date_input])
    for banned in ("patient", "name:", "age", "birth", "phone", "email", "address", "contact"):
        assert banned not in labels.replace("product name", "")


def test_missing_fields_show_explicit_errors(app):
    at, path = app
    by_label(at.button, "Submit report").click().run()
    shown = " ".join(m.value for m in at.markdown)
    assert at.error and "product_name is required" in shown
    assert "batch_id" in shown and "event_description is required for a Suspected Adverse Event" in shown
    assert count(db.connect(path), "reports") == 0


def test_submit_valid_report_then_dashboard_and_audit(app):
    at, path = app
    at.selectbox(key="category").set_value("Product Quality Complaint").run()
    by_label(at.text_input, "Product name").set_value("Product Alpha")
    by_label(at.text_input, "Batch / lot number (LOT-NNNNN)").set_value("LOT-88392")
    by_label(at.text_area, "Description").set_value("Tablet found cracked in blister pack (fictional).")
    by_label(at.button, "Submit report").click().run()
    assert not at.exception and at.success and "Report saved as REF-" in at.success[0].value
    conn = db.connect(path)
    assert count(conn, "reports") == 1
    assert [r["action"] for r in audit.list_audit(conn)] == ["REPORT_CREATED"]
    assert len(at.dataframe) >= 2  # dashboard tracker + audit trail


def test_bad_operator_id_is_rejected(app):
    at, _ = app
    by_label(at.text_input, "Operator id").set_value("Jane Doe").run()
    assert at.error and "synthetic" in at.error[0].value


def test_assistant_refuses_clinical_question(app):
    at, _ = app
    at.text_input(key="question").set_value("Did the drug cause this?").run()
    by_label(at.button, "Send").click().run()
    assert any("cannot assess causality" in e.value for e in at.error)


# --- demo walkthrough (DEMO.md, deliverable 7) ------------------------------------------------------
def test_demo_flow_two_reports_transition_rag_and_audit(conn, op, reviewer):
    from pharma_intake.agent.assistant import Assistant
    from pharma_intake.tools import ToolBox

    refs = seed.seed(conn)
    assert refs["pqc"] and refs["ae"] and refs["pqc"] != refs["ae"]
    tools = ToolBox(conn, op)
    assert {r["ref_id"]: r["status"] for r in tools.list_reports()} == {
        refs["pqc"]: "In Review",
        refs["ae"]: "New",
    }
    skip = tools.update_status({"ref_id": refs["ae"], "to_status": "Closed"})
    assert skip.code == "DOMAIN_ERROR"  # New -> Closed rejected

    assert tools.update_status({"ref_id": refs["pqc"], "to_status": "Closed"}).code == "PENDING_HUMAN_APPROVAL"
    assert ToolBox(conn, reviewer).review_closure({"ref_id": refs["pqc"], "decision": "approve"}).ok

    reply = Assistant(conn, tools).handle("What does the SOP say about lot LOT-88392?")
    assert reply.rag.found and set(reply.rag.stages) == {"bm25", "dense", "rrf", "rerank"}
    assert Assistant(conn, tools).handle("Did the drug cause this?").refused

    rows = tools.get_audit()
    actions = [r["action"] for r in rows]
    assert actions.count("REPORT_CREATED") == 2
    assert {"STATUS_CHANGED", "CLOSURE_REQUESTED", "CLOSURE_APPROVED"} <= set(actions)
    dump = str(rows)
    assert "cracked" not in dump and "breathing" not in dump
