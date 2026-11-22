import itertools

import pytest

from pharma_intake import audit, repository, workflow
from pharma_intake.errors import (
    InvalidTransition,
    NoPendingClosure,
    ReportFrozen,
    ReportNotFound,
    ReviewerRequired,
    SelfApproval,
    validate_model,
)
from pharma_intake.schemas import Actor, Decision, IntakeReport, Role, Status


@pytest.fixture
def ref(conn, op, payload):
    return repository.create_report(conn, validate_model(IntakeReport, payload()), op)


def move(conn, ref, op, reviewer, state: Status):
    """Bring a fresh report to ``state`` using only legal steps."""
    if state is not Status.NEW:
        workflow.request_transition(conn, ref, Status.IN_REVIEW, op)
    if state is Status.CLOSED:
        workflow.request_transition(conn, ref, Status.CLOSED, op)
        workflow.review_closure(conn, ref, Decision.APPROVE, reviewer)


def status(conn, ref) -> str:
    return repository.get_report(conn, ref)["status"]


@pytest.mark.parametrize("current, target", list(itertools.product(Status, Status)))
def test_all_nine_transition_pairs(conn, op, reviewer, payload, current, target):
    n = list(Status).index(current) * 3 + list(Status).index(target)
    ref = repository.create_report(
        conn, validate_model(IntakeReport, payload(description=f"pair {n}")), op
    )
    move(conn, ref, op, reviewer, current)
    if (current, target) == (Status.NEW, Status.IN_REVIEW):
        assert workflow.request_transition(conn, ref, target, op).outcome == workflow.CHANGED
        assert status(conn, ref) == "In Review"
    elif (current, target) == (Status.IN_REVIEW, Status.CLOSED):
        res = workflow.request_transition(conn, ref, target, op)
        assert res.outcome == "PENDING_HUMAN_APPROVAL"
        assert status(conn, ref) == "In Review"  # frozen, not Closed
    else:
        with pytest.raises(InvalidTransition):
            workflow.request_transition(conn, ref, target, op)
        assert status(conn, ref) == current.value


def test_invalid_transition_message_explains_lifecycle(conn, op, ref):
    with pytest.raises(InvalidTransition, match=r"New -> Closed.*New -> In Review -> Closed"):
        workflow.request_transition(conn, ref, Status.CLOSED, op)


def test_unknown_ref(conn, op):
    with pytest.raises(ReportNotFound):
        workflow.request_transition(conn, "REF-2026-9999", Status.IN_REVIEW, op)


def test_nothing_leaves_closed(conn, op, reviewer, ref):
    move(conn, ref, op, reviewer, Status.CLOSED)
    for target in Status:
        with pytest.raises(InvalidTransition):
            workflow.request_transition(conn, ref, target, op)
    assert status(conn, ref) == "Closed"


# --- HITL gate -------------------------------------------------------------------
def test_closure_request_freezes_state(conn, op, reviewer, ref):
    move(conn, ref, op, reviewer, Status.IN_REVIEW)
    workflow.request_transition(conn, ref, Status.CLOSED, op)
    assert status(conn, ref) == "In Review"
    for target in Status:
        with pytest.raises(ReportFrozen):
            workflow.request_transition(conn, ref, target, op)
    assert status(conn, ref) == "In Review"


def test_approval_closes_and_is_audited(conn, op, reviewer, ref):
    move(conn, ref, op, reviewer, Status.IN_REVIEW)
    workflow.request_transition(conn, ref, Status.CLOSED, op)
    res = workflow.review_closure(conn, ref, Decision.APPROVE, reviewer)
    assert res.status is Status.CLOSED and status(conn, ref) == "Closed"
    last = audit.list_audit(conn, ref)[-1]
    assert (last["action"], last["actor_id"], last["actor_role"]) == ("CLOSURE_APPROVED", "rev-001", "reviewer")
    assert (last["from_status"], last["to_status"]) == ("In Review", "Closed")
    assert repository.get_pending_closure(conn, ref) is None


def test_rejection_keeps_in_review_and_allows_new_request(conn, op, reviewer, ref):
    move(conn, ref, op, reviewer, Status.IN_REVIEW)
    workflow.request_transition(conn, ref, Status.CLOSED, op)
    workflow.review_closure(conn, ref, Decision.REJECT, reviewer)
    assert status(conn, ref) == "In Review"
    assert audit.list_audit(conn, ref)[-1]["action"] == "CLOSURE_REJECTED"
    assert workflow.request_transition(conn, ref, Status.CLOSED, op).outcome == "PENDING_HUMAN_APPROVAL"


def test_self_approval_blocked(conn, reviewer, ref):
    workflow.request_transition(conn, ref, Status.IN_REVIEW, reviewer)
    workflow.request_transition(conn, ref, Status.CLOSED, reviewer)
    with pytest.raises(SelfApproval):
        workflow.review_closure(conn, ref, Decision.APPROVE, reviewer)
    assert status(conn, ref) == "In Review"


def test_different_reviewer_can_approve(conn, reviewer, reviewer2, ref):
    workflow.request_transition(conn, ref, Status.IN_REVIEW, reviewer)
    workflow.request_transition(conn, ref, Status.CLOSED, reviewer)
    workflow.review_closure(conn, ref, Decision.APPROVE, reviewer2)
    assert status(conn, ref) == "Closed"


def test_operator_cannot_approve(conn, op, reviewer, ref):
    move(conn, ref, op, reviewer, Status.IN_REVIEW)
    workflow.request_transition(conn, ref, Status.CLOSED, op)
    other_operator = Actor(actor_id="op-002", role=Role.OPERATOR)
    with pytest.raises(ReviewerRequired):
        workflow.review_closure(conn, ref, Decision.APPROVE, other_operator)
    assert status(conn, ref) == "In Review"


def test_review_without_pending_request(conn, op, reviewer, ref):
    move(conn, ref, op, reviewer, Status.IN_REVIEW)
    with pytest.raises(NoPendingClosure):
        workflow.review_closure(conn, ref, Decision.APPROVE, reviewer)
    with pytest.raises(ReportNotFound):
        workflow.review_closure(conn, "REF-2026-9999", Decision.APPROVE, reviewer)


def test_only_one_pending_request_per_report(conn, op, ref, reviewer):
    move(conn, ref, op, reviewer, Status.IN_REVIEW)
    workflow.request_transition(conn, ref, Status.CLOSED, op)
    assert len(repository.list_pending_closures(conn)) == 1
    with pytest.raises(ReportFrozen):
        workflow.request_transition(conn, ref, Status.CLOSED, op)
    assert len(repository.list_pending_closures(conn)) == 1
