"""Offline auditor behaviour and isolation from any network capability."""

from __future__ import annotations

import inspect

import pytest

from core import offline_auditor
from core.models import AuditMode, AuditStatus
from core.offline_auditor import OfflineAuditor, score_candidate
from utils.threading_utils import TaskCancelled


class RecordingContext:
    def __init__(self, cancel_after: int | None = None) -> None:
        self.cancel_after = cancel_after
        self.checks = 0
        self.events: list[str] = []

    def check_cancelled(self) -> None:
        self.checks += 1
        if self.cancel_after is not None and self.checks >= self.cancel_after:
            raise TaskCancelled()

    def progress(self, message: str = "", **kwargs) -> None:
        self.events.append(message)


def test_strong_and_weak_scoring():
    strong = score_candidate("Xk9#mQ2!pL4z")
    assert strong.score >= 70
    assert strong.weak is False
    assert "shorter" not in " ".join(strong.reasons)

    common = score_candidate("password123")
    assert common.weak is True
    assert common.score <= 20
    assert "common password" in common.reasons

    digits = score_candidate("12345678")
    assert digits.weak is True
    assert "digits only" in digits.reasons

    short = score_candidate("abc")
    assert short.weak is True
    assert any("shorter" in reason for reason in short.reasons)


def test_audit_counts_and_report_shape():
    candidates = ["password123", "Xk9#mQ2!pL4z", "abc", "12345678", "Tr0ub4dor&3x!"]
    context = RecordingContext()
    report = OfflineAuditor().audit(
        candidates, target_ssid="Home", target_bssid="AA:BB:CC:DD:EE:01", context=context
    )

    assert report.audit_type is AuditMode.OFFLINE
    assert report.authorized is False
    assert report.status is AuditStatus.COMPLETED
    assert report.candidates_analyzed == 5
    assert report.valid_candidates == 4
    assert report.weak_candidates == 2
    assert report.invalid_candidates == 1
    assert report.verified_password is None
    assert report.started_at is not None and report.ended_at is not None
    assert "no network connection" in report.message.lower()
    assert report.recommendations
    assert context.events[-1].startswith("Offline analysis complete")


def test_audit_empty_candidate_set():
    report = OfflineAuditor().audit([])
    assert report.candidates_analyzed == 0
    assert report.valid_candidates == 0
    assert any("none of the candidates" in tip.lower() for tip in report.recommendations)


def test_audit_cancellation_propagates():
    context = RecordingContext(cancel_after=1)
    with pytest.raises(TaskCancelled):
        OfflineAuditor().audit(["Xk9#mQ2!pL4z"], context=context)


def test_auditor_has_no_network_surface():
    auditor = OfflineAuditor()
    assert not hasattr(auditor, "connect")
    assert not hasattr(auditor, "verify")
    assert not hasattr(auditor, "backend")
    assert not hasattr(auditor, "manager")

    signature = inspect.signature(OfflineAuditor.audit)
    forbidden = {"backend", "manager", "network", "connection"}
    assert forbidden.isdisjoint(signature.parameters)

    source = inspect.getsource(offline_auditor)
    assert "core.network_manager" not in source
    assert "core.backend" not in source
    assert "subprocess" not in source
    assert "socket" not in source


def test_audit_cannot_reach_a_monkeypatched_manager(monkeypatch):
    from core.network_manager import NetworkManager

    calls: list[str] = []

    def explode(self, *args, **kwargs):
        calls.append("connect")
        raise AssertionError("offline auditor must never connect")

    monkeypatch.setattr(NetworkManager, "connect", explode)
    report = OfflineAuditor().audit(["Xk9#mQ2!pL4z"])
    assert report.valid_candidates == 1
    assert calls == []
