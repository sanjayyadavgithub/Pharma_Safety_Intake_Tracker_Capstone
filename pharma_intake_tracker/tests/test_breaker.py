import pytest

from pharma_intake import config
from pharma_intake.agent.breaker import CircuitBreaker
from pharma_intake.errors import CircuitOpen


def test_threshold_is_more_than_two_consecutive():
    assert config.BREAKER_MAX_CONSECUTIVE == 2


def test_two_allowed_third_trips():
    b = CircuitBreaker()
    assert b.record_failure("t", "a") is False
    assert b.record_failure("t", "a") is False
    assert not b.is_open("t")
    assert b.record_failure("t", "a") is True
    assert b.is_open("t")


def test_success_resets_counter():
    b = CircuitBreaker()
    b.record_failure("t", "a")
    b.record_failure("t", "a")
    b.record_success("t")
    assert b.consecutive_failures == 0
    assert b.record_failure("t", "a") is False
    assert b.record_failure("t", "a") is False
    assert b.record_failure("t", "a") is True


def test_different_signature_resets():
    b = CircuitBreaker()
    b.record_failure("t", "a")
    b.record_failure("t", "a")
    b.record_failure("t", "b")
    assert b.consecutive_failures == 1
    b.record_failure("t", "a")
    assert not b.is_open("t")


def test_different_tool_resets():
    b = CircuitBreaker()
    b.record_failure("t1", "a")
    b.record_failure("t1", "a")
    b.record_failure("t2", "a")
    assert b.consecutive_failures == 1 and not b.is_open("t1")


def test_open_breaker_blocks_until_reset():
    b = CircuitBreaker()
    for _ in range(3):
        b.record_failure("t", "a")
    with pytest.raises(CircuitOpen):
        b.check("t")
    b.check("other")  # other tools unaffected
    b.reset("t")
    b.check("t")
    assert b.consecutive_failures == 0


def test_trip_reported_only_once():
    b = CircuitBreaker()
    results = [b.record_failure("t", "a") for _ in range(5)]
    assert results == [False, False, True, False, False]


def test_reset_all():
    b = CircuitBreaker()
    for _ in range(3):
        b.record_failure("t1", "a")
        b.record_failure("t2", "b")
    b.reset()
    b.check("t1")
    b.check("t2")
