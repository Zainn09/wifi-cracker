"""Gated, single-shot live verification.

Exactly one candidate is tried for exactly one authorized network. The candidate
lives only in memory and in a uniquely named temporary Windows profile which is
removed in a ``finally`` block. Nothing is logged or written to config.

This is not a cracking loop: the UI can call :meth:`LiveVerifier.verify` once per
authorization token, and :class:`core.authorization.AuthorizationManager` enforces
TTL, single use, cooldown and a 5-per-10-minute budget.
"""

from __future__ import annotations

import secrets
import time
from datetime import datetime, timezone

from config import LIVE_VERIFY_TIMEOUT_SECONDS
from core.authorization import AuthorizationError, AuthorizationManager, AuthorizationToken
from core.backend import BackendError
from core.models import AuditMode, AuditReport, AuditStatus
from core.network_manager import NetworkManager
from core.profile_xml import build_profile_xml
from utils.security import Secret
from utils.threading_utils import TaskCancelled
from utils.validators import ValidationError, validate_wpa_key

_TEMP_PREFIX = "WFE-Verify-"


class LiveVerifier:
    def __init__(self, manager: NetworkManager, authorization: AuthorizationManager) -> None:
        self._manager = manager
        self._authorization = authorization

    def verify(
        self,
        token: str | AuthorizationToken,
        candidate: str,
        *,
        context=None,
        timeout: float = LIVE_VERIFY_TIMEOUT_SECONDS,
        poll_interval: float = 0.4,
    ) -> AuditReport:
        """Run one gated verification attempt and always clean up the temp profile."""
        started = datetime.now(timezone.utc).astimezone()
        token_value = token.value if isinstance(token, AuthorizationToken) else str(token)
        report = AuditReport(
            target_ssid="",
            audit_type=AuditMode.LIVE,
            authorized=False,
            started_at=started,
            status=AuditStatus.FAILED,
            message="The live verification did not run.",
        )

        try:
            clean_candidate = validate_wpa_key(candidate)
        except ValidationError as exc:
            report.message = f"Invalid candidate: {exc} No attempt was made."
            report.ended_at = datetime.now(timezone.utc).astimezone()
            return report

        try:
            grant = self._authorization.peek(token_value)
        except AuthorizationError as exc:
            report.status = AuditStatus.REFUSED
            report.message = str(exc)
            report.ended_at = datetime.now(timezone.utc).astimezone()
            return report

        report.target_ssid = grant.ssid
        report.target_bssid = grant.bssid

        baseline = self._safe_current()
        if baseline is not None and baseline.ssid == grant.ssid:
            report.status = AuditStatus.REFUSED
            report.message = (
                "This computer is already connected to the target network. Disconnect it "
                "first so the result cannot be confused with the existing connection."
            )
            report.ended_at = datetime.now(timezone.utc).astimezone()
            return report

        try:
            grant = self._authorization.consume(token_value)
        except AuthorizationError as exc:
            report.status = AuditStatus.REFUSED
            report.message = str(exc)
            report.ended_at = datetime.now(timezone.utc).astimezone()
            return report

        report.authorized = True
        report.candidates_analyzed = 1
        report.valid_candidates = 1
        previous_label = (
            f"Previous connection: {baseline.display_ssid}." if baseline else "No prior connection."
        )
        temp_name = f"{_TEMP_PREFIX}{secrets.token_hex(6)}"
        profile_attempted = False
        connect_attempted = False

        try:
            _check_cancelled(context)
            xml = build_profile_xml(grant.ssid, clean_candidate, profile_name=temp_name)
            profile_attempted = True
            self._manager.set_profile(xml, overwrite=False)
            _check_cancelled(context)
            connect_attempted = True
            self._manager.connect(grant.ssid, temp_name, grant.bssid)
            connected = self._wait_for_connection(grant, context, timeout, poll_interval)
            if connected:
                report.status = AuditStatus.VERIFIED
                report.verified_password = Secret(clean_candidate, label=grant.ssid)
                report.message = (
                    f"The candidate authenticated to '{grant.ssid}'. {previous_label} "
                    "The temporary profile was removed."
                )
            else:
                report.status = AuditStatus.NOT_VERIFIED
                report.message = (
                    f"'{grant.ssid}' did not accept the candidate within {timeout:.0f} seconds. "
                    "The passphrase is likely wrong, or the network is out of range. "
                    f"{previous_label} The temporary profile was removed."
                )
        except TaskCancelled:
            report.status = AuditStatus.CANCELLED
            report.message = "Live verification was cancelled; cleanup is in progress."
        except BackendError as exc:
            report.status = AuditStatus.NOT_VERIFIED
            report.message = f"{_safe_message(exc)} {previous_label} Cleanup ran."
        except Exception as exc:
            report.status = AuditStatus.FAILED
            report.message = f"{type(exc).__name__}: {_safe_message(exc)}"
        finally:
            cleanup = self._cleanup(temp_name, grant, profile_attempted, connect_attempted)
            report.warnings.extend(cleanup)
            report.ended_at = datetime.now(timezone.utc).astimezone()
        return report

    # ------------------------------------------------------------------ polling
    def _wait_for_connection(
        self, grant: AuthorizationToken, context, timeout: float, poll_interval: float
    ) -> bool:
        deadline = time.monotonic() + max(0.0, float(timeout))
        while True:
            _check_cancelled(context)
            connection = self._safe_current()
            if connection is not None and connection.ssid == grant.ssid:
                if not grant.bssid or not connection.bssid:
                    return True
                if connection.bssid.upper() == grant.bssid.upper():
                    return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(max(0.0, float(poll_interval)))

    # ------------------------------------------------------------------ cleanup
    def _cleanup(
        self,
        temp_name: str,
        grant: AuthorizationToken,
        profile_attempted: bool,
        connect_attempted: bool,
    ) -> list[str]:
        warnings: list[str] = []
        if connect_attempted:
            connection = self._safe_current()
            if connection is not None and connection.ssid == grant.ssid:
                try:
                    self._manager.disconnect()
                except Exception as exc:
                    warnings.append(f"Could not disconnect from the test network: {_safe_message(exc)}")
        if profile_attempted:
            try:
                self._manager.delete_profile(temp_name)
            except Exception as exc:
                warnings.append(f"Could not remove the temporary profile: {_safe_message(exc)}")
        return warnings

    def _safe_current(self):
        try:
            return self._manager.current_connection()
        except Exception:
            return None


def _check_cancelled(context) -> None:
    if context is None:
        return
    check = getattr(context, "check_cancelled", None)
    if callable(check):
        check()


def _safe_message(exc: BaseException) -> str:
    text = str(exc).strip()
    return text[:300] if text else "The WLAN service returned an error."
