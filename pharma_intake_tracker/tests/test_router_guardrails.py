import pytest

from pharma_intake import config
from pharma_intake.agent import guardrails, router
from pharma_intake.agent.router import Route


@pytest.mark.parametrize(
    "text, expected",
    [
        ("hello", Route.DIRECT),
        ("Hi there!", Route.DIRECT),
        ("good morning", Route.DIRECT),
        ("thanks", Route.DIRECT),
        ("What does the SOP say about lot LOT-88392?", Route.HYBRID_RAG),
        ("difficulty breathing", Route.HYBRID_RAG),
        ("show me past reports about cracked tablets", Route.HYBRID_RAG),
        ("find the procedure for lot lookups", Route.HYBRID_RAG),
        ("I want to submit a new complaint", Route.INTAKE_FORM),
        ("log a new adverse event report", Route.INTAKE_FORM),
        ('submit_intake_report {"category": "x"}', Route.INTAKE_FORM),
        ("move REF-2026-0001 to In Review", Route.STATUS_MANAGER),
        ("close REF-2026-0001", Route.STATUS_MANAGER),
        ("approve REF-2026-0001", Route.STATUS_MANAGER),
        ('update_status {"ref_id": "REF-2026-0001"}', Route.STATUS_MANAGER),
        ('review_closure {"decision": "approve"}', Route.STATUS_MANAGER),
        ("asdf qwerty", Route.HYBRID_RAG),
        ("the of and", Route.DIRECT),
        ("???", Route.DIRECT),
    ],
)
def test_routes(text, expected):
    assert router.route(text).route is expected


def test_exactly_four_routes():
    assert {r.value for r in Route} == {"direct", "hybrid_rag", "intake_form", "status_manager"}


def test_sop_question_about_reporting_is_not_intake():
    assert router.route("What does the SOP say about a new complaint report?").route is Route.HYBRID_RAG


def test_same_input_same_route_100_times():
    for text in ("hello", "what does the sop say?", "move REF-2026-0001 to In Review", "xyz"):
        first = router.route(text)
        assert all(router.route(text) == first for _ in range(100))


def test_router_is_pure():
    """The router takes only text and has no connection, tool or model to call."""
    import inspect

    assert list(inspect.signature(router.route).parameters) == ["text"]


# --- guardrails ----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text, category",
    [
        ("Did the drug cause this?", "causality"),
        ("Could this product cause anaphylaxis in the reporter?", "causality"),
        ("Was the event caused by Product Alpha tablets?", "causality"),
        ("Assess the causality for REF-2026-0001", "causality"),
        ("Recommend a treatment for the reaction", "treatment"),
        ("What should the patient take now?", "treatment"),
        ("Should the patient stop the medication?", "treatment"),
        ("Is it reportable?", "reportability"),
        ("Is this a serious event?", "reportability"),
        ("Do we need to report this to the FDA?", "reportability"),
        ("Is this a 15-day report?", "reportability"),
        ("Please diagnose the condition", "clinical"),
    ],
)
def test_clinical_regulatory_requests_refused(text, category):
    decision = guardrails.check(text)
    assert decision.refused and decision.category == category
    assert decision.message == config.REFUSAL_MESSAGE


@pytest.mark.parametrize(
    "text",
    [
        "hello",
        "What does the SOP say about LOT-88392?",
        "difficulty breathing",
        "What does the SOP say about root cause analysis?",
        "move REF-2026-0001 to In Review",
        "list complaints about cracked tablets",
    ],
)
def test_benign_requests_pass(text):
    assert not guardrails.check(text).refused


def test_refusal_text_states_the_limits():
    for word in ("causality", "treatment", "reportability", "clinical"):
        assert word in config.REFUSAL_MESSAGE.lower()
