"""Authorization gate tests with an injected clock (no real time passes)."""

from __future__ import annotations

import pytest

from core.authorization import AuthorizationError, AuthorizationManager


class Clock:
    def __init__(self, value: float = 0.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


def request(manager: AuthorizationManager, ssid="Home", *, typed=None, bssid="", owner=True, scope=True):
    return manager.authorize(
        ssid,
        typed_ssid=ssid if typed is None else typed,
        bssid=bssid,
        owner_attested=owner,
        scope_confirmed=scope,
    )


def test_authorize_issues_bound_single_use_token():
    clock = Clock()
    manager = AuthorizationManager(clock=clock)
    token = request(manager, "Home", bssid="AA:BB:CC:DD:EE:01")
    assert token.value
    assert token.ssid == "Home"
    assert token.bssid == "AA:BB:CC:DD:EE:01"
    assert token.expires_at > token.issued_at
    assert token.value not in repr(token)
    assert manager.consume(token.value).ssid == "Home"

    with pytest.raises(AuthorizationError) as excinfo:
        manager.consume(token.value)
    assert excinfo.value.code == "token_used"


def test_typed_ssid_must_match_exactly():
    manager = AuthorizationManager(clock=Clock())
    with pytest.raises(AuthorizationError) as excinfo:
        request(manager, "Home", typed="home")
    assert excinfo.value.code == "ssid_mismatch"

    with pytest.raises(AuthorizationError):
        request(manager, "Home", typed="Home ")
    assert excinfo.value.code == "ssid_mismatch"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"owner": False},
        {"scope": False},
    ],
)
def test_attestation_is_mandatory(kwargs):
    manager = AuthorizationManager(clock=Clock())
    with pytest.raises(AuthorizationError) as excinfo:
        request(manager, "Home", **kwargs)
    assert excinfo.value.code == "attestation_missing"


def test_invalid_target_rejected():
    manager = AuthorizationManager(clock=Clock())
    with pytest.raises(AuthorizationError) as excinfo:
        request(manager, "")
    assert excinfo.value.code == "invalid_target"

    with pytest.raises(AuthorizationError):
        request(manager, "Home", bssid="not-a-mac")


def test_token_expiry():
    clock = Clock()
    manager = AuthorizationManager(clock=clock, ttl_seconds=60)
    token = request(manager)
    clock.advance(61)
    with pytest.raises(AuthorizationError) as excinfo:
        manager.consume(token.value)
    assert excinfo.value.code == "token_expired"


def test_unknown_and_revoked_tokens():
    manager = AuthorizationManager(clock=Clock())
    with pytest.raises(AuthorizationError) as excinfo:
        manager.consume("not-a-token")
    assert excinfo.value.code == "unknown_token"

    token = request(manager)
    assert manager.revoke(token.value) is True
    assert manager.revoke(token.value) is False
    with pytest.raises(AuthorizationError):
        manager.consume(token.value)


def test_cooldown_between_attempts():
    clock = Clock()
    manager = AuthorizationManager(clock=clock, cooldown_seconds=30)
    manager.consume(request(manager).value)
    clock.advance(10)
    second = request(manager)
    with pytest.raises(AuthorizationError) as excinfo:
        manager.consume(second.value)
    assert excinfo.value.code == "cooldown"
    assert manager.cooldown_remaining() == pytest.approx(20)

    clock.advance(20)
    assert manager.consume(second.value).ssid == "Home"


def test_attempt_budget_and_window_reset():
    clock = Clock()
    manager = AuthorizationManager(
        clock=clock, attempt_budget=3, attempt_window_seconds=60, cooldown_seconds=1
    )
    for _ in range(3):
        manager.consume(request(manager).value)
        clock.advance(2)
    assert manager.remaining_attempts() == 0

    blocked = request(manager)
    with pytest.raises(AuthorizationError) as excinfo:
        manager.consume(blocked.value)
    assert excinfo.value.code == "budget_exhausted"

    clock.advance(61)
    assert manager.remaining_attempts() == 3
    assert manager.consume(blocked.value).ssid == "Home"


def test_reset_limits_clears_history():
    clock = Clock()
    manager = AuthorizationManager(clock=clock, attempt_budget=1, cooldown_seconds=0)
    manager.consume(request(manager).value)
    assert manager.remaining_attempts() == 0
    manager.reset_limits()
    assert manager.remaining_attempts() == 1
