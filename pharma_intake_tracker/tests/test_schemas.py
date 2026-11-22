from datetime import date, timedelta

import pytest

from pharma_intake import config
from pharma_intake.errors import IntakeValidationError, validate_model
from pharma_intake.schemas import (
    Actor,
    Category,
    IntakeReport,
    ReporterType,
    find_pii,
)


def validate(data):
    return validate_model(IntakeReport, data)


def messages(data) -> str:
    with pytest.raises(IntakeValidationError) as exc:
        validate(data)
    return " | ".join(e.message for e in exc.value.errors)


# --- categories / enums ---------------------------------------------------
def test_both_categories_accepted(payload, ae_payload):
    assert validate(payload()).category is Category.PQC
    assert validate(ae_payload()).category is Category.AE


def test_other_categories_rejected(payload):
    assert "category must be one of" in messages(payload(category="Medical Inquiry"))


def test_reporter_type_enum(payload):
    assert {r.value for r in ReporterType} == set(config.REPORTER_TYPES)
    assert "reporter_type must be one of" in messages(payload(reporter_type="Alien"))
    for rtype in config.REPORTER_TYPES:
        assert validate(payload(reporter_type=rtype)).reporter_type.value == rtype


# --- mandatory fields -----------------------------------------------------
@pytest.mark.parametrize(
    "field", ["category", "product_name", "batch_id", "date_received", "reporter_type", "description"]
)
def test_each_mandatory_field_named_when_missing(payload, field):
    data = payload()
    del data[field]
    assert f"{field} is required" in messages(data)


@pytest.mark.parametrize("field", ["product_name", "description"])
def test_whitespace_only_text_is_missing(payload, field):
    assert f"{field} is required and must not be blank" in messages(payload(**{field: "   \t "}))


def test_all_errors_reported_together():
    msg = messages({})
    for field in ("category", "product_name", "batch_id", "date_received", "reporter_type", "description"):
        assert field in msg


# --- batch regex ------------------------------------------------------------
def test_valid_lot(payload):
    assert validate(payload(batch_id="LOT-88392")).batch_id == "LOT-88392"


@pytest.mark.parametrize(
    "bad", ["LOT-1234", "LOT-123456", "XLOT-12345", "lot-12345", "LOT12345", "LOT-12A45", "LOT-１２３４５", ""]
)
def test_invalid_lot_rejected_by_schema(payload, bad):
    msg = messages(payload(batch_id=bad))
    assert "batch_id" in msg and "LOT-NNNNN" in msg or "batch_id is required" in msg


# --- adverse event extensions -------------------------------------------------
def test_ae_requires_event_description(ae_payload):
    assert "event_description is required for a Suspected Adverse Event" in messages(
        ae_payload(event_description=None)
    )


def test_ae_requires_onset_date(ae_payload):
    assert "event_onset_date is required for a Suspected Adverse Event" in messages(
        ae_payload(event_onset_date=None)
    )


def test_ae_missing_both_reports_both(ae_payload):
    msg = messages(ae_payload(event_description=None, event_onset_date=None))
    assert "event_description is required" in msg and "event_onset_date is required" in msg


def test_pqc_rejects_ae_fields(payload):
    msg = messages(payload(event_description="x", event_onset_date=date.today().isoformat()))
    assert "event_description applies only to a Suspected Adverse Event" in msg
    assert "event_onset_date applies only to a Suspected Adverse Event" in msg


def test_pqc_accepts_blank_ae_fields(payload):
    report = validate(payload(event_description="  ", event_onset_date=""))
    assert report.event_description is None and report.event_onset_date is None


def test_onset_after_received_rejected(ae_payload):
    received = date.today() - timedelta(days=5)
    msg = messages(
        ae_payload(date_received=received.isoformat(), event_onset_date=(received + timedelta(days=1)).isoformat())
    )
    assert "event_onset_date must be on or before date_received" in msg


def test_onset_on_received_ok(ae_payload):
    today = date.today().isoformat()
    assert validate(ae_payload(date_received=today, event_onset_date=today)).event_onset_date == date.today()


def test_onset_in_future_rejected(ae_payload):
    future = (date.today() + timedelta(days=3)).isoformat()
    assert "event_onset_date must not be in the future" in messages(ae_payload(event_onset_date=future))


def test_date_received_in_future_rejected(payload):
    future = (date.today() + timedelta(days=1)).isoformat()
    assert "date_received must not be in the future" in messages(payload(date_received=future))


def test_bad_date_format(payload):
    assert "date_received must be a valid date in YYYY-MM-DD format" in messages(
        payload(date_received="31/12/2025")
    )


# --- data minimisation ------------------------------------------------------
def test_no_patient_or_contact_fields_exist():
    forbidden = {
        "patient_name", "name", "age", "patient_age", "dob", "date_of_birth", "address",
        "phone", "email", "contact", "channel", "medical_history", "ssn",
    }
    assert not forbidden & set(IntakeReport.model_fields)


def test_extra_fields_forbidden(payload):
    assert "patient_name is not an accepted field" in messages(payload(patient_name="x"))


@pytest.mark.parametrize(
    "text, kind",
    [
        ("contact me at someone@example.com", "email"),
        ("call 555-123-4567 tomorrow", "phone"),
        ("call (555) 123-4567", "phone"),
        ("ssn 123-45-6789", "ssn"),
        ("Patient Name: someone", "patient_name"),
        ("DOB: 01/01/1990", "date_of_birth"),
    ],
)
def test_pii_patterns_rejected_without_echo(payload, ae_payload, text, kind):
    assert kind in find_pii(text)
    for data in (payload(description=text), ae_payload(event_description=text)):
        msg = messages(data)
        assert "PII-like content" in msg and kind in msg
        assert text not in msg and "someone" not in msg


def test_lot_numbers_and_dates_are_not_pii(payload):
    assert find_pii("LOT-88392 received 2026-01-15 in REF-2026-0001") == []
    validate(payload(description="Lot LOT-88392 received 2026-01-15"))


def test_errors_never_echo_description(payload):
    secret = "jane.doe@example.com"
    msg = messages(payload(description=secret))
    assert secret not in msg and "jane" not in msg


# --- limits / edge cases ------------------------------------------------------
def test_description_length_cap(payload):
    assert validate(payload(description="a" * config.MAX_TEXT_LEN))
    assert "exceeds the maximum length" in messages(payload(description="a" * (config.MAX_TEXT_LEN + 1)))


def test_unicode_accepted(payload):
    assert validate(payload(product_name="Produkt Äöü 薬", description="Tablette cassée — 割れ"))


def test_text_is_stripped(payload):
    assert validate(payload(product_name="  Product Alpha  ")).product_name == "Product Alpha"


def test_actor_id_must_be_synthetic():
    assert Actor(actor_id="op-001", role="operator")
    for bad in ("Jane Doe", "jane@example.com", "op-1", "OP-001"):
        with pytest.raises(ValueError):
            Actor(actor_id=bad, role="operator")
