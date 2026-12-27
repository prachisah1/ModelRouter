from modelrouter.providers import CircuitBreaker

def test_breaker_opens_after_threshold():
    breaker = CircuitBreaker(threshold=2, reset_seconds=30)
    breaker.failure()
    assert not breaker.is_open
    breaker.failure()
    assert breaker.is_open

def test_success_resets_breaker():
    breaker = CircuitBreaker(threshold=2, reset_seconds=30)
    breaker.failure()
    breaker.success()
    assert breaker.failures == 0
    assert not breaker.is_open
