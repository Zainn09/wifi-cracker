"""Gated live verification with the fake backend: success, failure, timeout, cleanup."""

from __future__ import annotations

import logging

from core.authorization import AuthorizationManager
from core.backend import FakeWlanBackend
from core.live_verifier import LiveVerifier
from core.models import AuditStatus, WifiNetwork
from core.network_manager import NetworkManager
from utils.threading_utils import TaskCancelled


class CancellingContext:
    def __init__(self, cancel_after: int) -> None:
        self.cancel_after = cancel_after
        self.checks = 0

    def check_cancelled(self) -> None:
        self.checks += 1
        if self.checks >= self.cancel_after:
            raise TaskCancelled()


def setup(profiles=None, *, expected=None, connect_behavior="success", set_profile_error=None):
    fake = FakeWlanBackend(
        networks=[WifiNetwork(ssid="Home", bssid="AA:BB:CC:DD:EE:01", signal_percent=88)],
        profiles=profiles or {},
    )
    if expected:
        fake.expected_keys = {"Home": expected}
    fake.connect_behavior = connect_behavior
    fake.set_profile_error = set_profile_error
    manager = NetworkManager(backend=fake)
    authorization = AuthorizationManager()
    verifier = LiveVerifier(manager, authorization)
    return fake, manager, authorization, verifier


def token_for(authorization: AuthorizationManager, ssid="Home", bssid="AA:BB:CC:DD:EE:01"):
    return authorization.authorize(
        ssid,
        typed_ssid=ssid,
        bssid=bssid,
        owner_attested=True,
        scope_confirmed=True,
    )


def temp_names(fake: FakeWlanBackend) -> list[str]:
    return list(fake.set_profile_calls)


def test_success_verifies_and_cleans_up():
    fake, manager, authorization, verifier = setup()
    token = token_for(authorization)

    report = verifier.verify(token, "correct-passphrase", timeout=1.0, poll_interval=0.0)

    assert report.status is AuditStatus.VERIFIED
    assert report.authorized is True
    assert report.candidates_analyzed == 1
    assert report.verified_password is not None
    assert report.verified_password.reveal() == "correct-passphrase"
    assert "correct-passphrase" not in str(report)
    temp = fake.set_profile_calls[0]
    assert temp.startswith("WFE-Verify-")
    assert temp in fake.delete_profile_calls
    assert fake.current_connection("{FAKE-GUID}") is None
    assert fake.disconnect_calls == 1


def test_wrong_candidate_is_not_verified_and_profile_removed():
    fake, manager, authorization, verifier = setup(expected={"right-passphrase"})
    token = token_for(authorization)

    report = verifier.verify(token, "wrong-passphrase", timeout=1.0, poll_interval=0.0)

    assert report.status is AuditStatus.NOT_VERIFIED
    assert report.verified_password is None
    assert "wrong-passphrase" not in report.message
    assert fake.set_profile_calls[0] in fake.delete_profile_calls
    assert fake.current_connection("{FAKE-GUID}") is None


def test_timeout_is_reported_and_cleaned_up():
    fake, manager, authorization, verifier = setup(connect_behavior="timeout")
    token = token_for(authorization)

    report = verifier.verify(token, "some-passphrase", timeout=0.05, poll_interval=0.01)

    assert report.status is AuditStatus.NOT_VERIFIED
    assert "did not accept" in report.message
    assert fake.delete_profile_calls
    assert fake.current_connection("{FAKE-GUID}") is None


def test_set_profile_failure_does_not_leave_a_profile():
    fake, manager, authorization, verifier = setup(set_profile_error="Access is denied.")
    token = token_for(authorization)

    report = verifier.verify(token, "some-passphrase", timeout=0.05, poll_interval=0.0)

    assert report.status is AuditStatus.NOT_VERIFIED
    assert "Access is denied" in report.message
    assert fake.delete_profile_calls
    assert fake.connect_calls == []


def test_unknown_token_is_refused_before_any_change():
    fake, manager, authorization, verifier = setup()

    report = verifier.verify("not-a-real-token", "some-passphrase")

    assert report.status is AuditStatus.REFUSED
    assert report.authorized is False
    assert fake.set_profile_calls == []
    assert fake.delete_profile_calls == []
    assert fake.connect_calls == []


def test_already_connected_target_is_refused_without_spending_token():
    fake, manager, authorization, verifier = setup()
    fake.set_connected("Home", "AA:BB:CC:DD:EE:01")
    token = token_for(authorization)

    refused = verifier.verify(token, "some-passphrase")
    assert refused.status is AuditStatus.REFUSED
    assert "already connected" in refused.message.lower()
    assert fake.set_profile_calls == []

    fake.set_disconnected()
    accepted = verifier.verify(token, "correct-passphrase", timeout=1.0, poll_interval=0.0)
    assert accepted.status is AuditStatus.VERIFIED


def test_token_cannot_be_replayed():
    fake, manager, authorization, verifier = setup()
    token = token_for(authorization)

    first = verifier.verify(token, "correct-passphrase", timeout=1.0, poll_interval=0.0)
    assert first.status is AuditStatus.VERIFIED
    second = verifier.verify(token, "correct-passphrase", timeout=1.0, poll_interval=0.0)

    assert second.status is AuditStatus.REFUSED
    assert second.authorized is False
    assert len(fake.set_profile_calls) == 1


def test_cooldown_is_reported_for_a_second_token():
    fake, manager, authorization, verifier = setup()
    first = verifier.verify(
        token_for(authorization), "correct-passphrase", timeout=1.0, poll_interval=0.0
    )
    assert first.status is AuditStatus.VERIFIED

    second = verifier.verify(
        token_for(authorization), "correct-passphrase", timeout=1.0, poll_interval=0.0
    )
    assert second.status is AuditStatus.REFUSED
    assert "Cooldown" in second.message
    assert len(fake.set_profile_calls) == 1


def test_cancellation_stops_polling_and_cleans_up():
    fake, manager, authorization, verifier = setup(connect_behavior="timeout")
    token = token_for(authorization)

    report = verifier.verify(
        token,
        "some-passphrase",
        context=CancellingContext(cancel_after=3),
        timeout=5.0,
        poll_interval=0.0,
    )

    assert report.status is AuditStatus.CANCELLED
    assert fake.delete_profile_calls
    assert fake.current_connection("{FAKE-GUID}") is None


def test_invalid_candidate_does_not_spend_the_token():
    fake, manager, authorization, verifier = setup()
    token = token_for(authorization)

    report = verifier.verify(token, "short", timeout=0.05, poll_interval=0.0)
    assert report.status is AuditStatus.FAILED
    assert fake.set_profile_calls == []

    # The token is still valid because no attempt happened.
    assert authorization.consume(token.value).ssid == "Home"


def test_candidate_is_never_logged(caplog):
    fake, manager, authorization, verifier = setup()
    token = token_for(authorization)
    with caplog.at_level(logging.DEBUG):
        report = verifier.verify(token, "correct-passphrase", timeout=1.0, poll_interval=0.0)
    assert report.status is AuditStatus.VERIFIED
    assert "correct-passphrase" not in caplog.text
