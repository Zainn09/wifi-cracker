"""Attestation-gated authorization for the single live credential check.

Nothing here talks to a network. It only decides whether one verification attempt
is allowed: the user must type the exact SSID, attest ownership/permission, confirm
the single-shot scope, and then spend a short-lived, single-use token.

Limits: 30 minute token TTL, 5 attempts per 10 minutes, at least 30 seconds between
attempts. Attempt timestamps use an injectable monotonic clock for testability.
"""

from __future__ import annotations

import math
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from config import (
    AUTHORIZATION_TTL_SECONDS,
    LIVE_ATTEMPT_BUDGET,
    LIVE_ATTEMPT_COOLDOWN_SECONDS,
    LIVE_ATTEMPT_WINDOW_SECONDS,
)
from utils.validators import ValidationError, validate_bssid, validate_ssid


class AuthorizationError(RuntimeError):
    """An attempt was refused. ``code`` is stable for UI messaging."""

    def __init__(self, message: str, *, code: str = "denied") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class AuthorizationToken:
    value: str
    ssid: str
    bssid: str
    issued_at: datetime
    expires_at: datetime

    def __str__(self) -> str:
        return f"AuthorizationToken(ssid={self.ssid!r}, expires={self.expires_at.isoformat()})"

    __repr__ = __str__


@dataclass
class _Grant:
    token: AuthorizationToken
    expires_at_monotonic: float
    used: bool = False


class AuthorizationManager:
    def __init__(
        self,
        *,
        ttl_seconds: int = AUTHORIZATION_TTL_SECONDS,
        attempt_budget: int = LIVE_ATTEMPT_BUDGET,
        attempt_window_seconds: int = LIVE_ATTEMPT_WINDOW_SECONDS,
        cooldown_seconds: int = LIVE_ATTEMPT_COOLDOWN_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_seconds = max(60, int(ttl_seconds))
        self.attempt_budget = max(1, int(attempt_budget))
        self.attempt_window_seconds = max(1, int(attempt_window_seconds))
        self.cooldown_seconds = max(0, int(cooldown_seconds))
        self._clock = clock
        self._grant_lock = threading.RLock()
        self._grants: dict[str, _Grant] = {}
        self._attempts: list[float] = []

    # ------------------------------------------------------------------ request
    def authorize(
        self,
        ssid: str,
        *,
        typed_ssid: str,
        bssid: str = "",
        owner_attested: bool,
        scope_confirmed: bool,
    ) -> AuthorizationToken:
        """Validate the attestation gate and issue one single-use token."""
        if not owner_attested:
            raise AuthorizationError(
                "Confirm that this is your own network or you have explicit permission "
                "to test it.",
                code="attestation_missing",
            )
        if not scope_confirmed:
            raise AuthorizationError(
                "Confirm that exactly one credential will be checked, without looping.",
                code="attestation_missing",
            )
        if typed_ssid != ssid:
            raise AuthorizationError(
                "The typed SSID does not match the selected network. Type it exactly, "
                "including spaces and capitalisation.",
                code="ssid_mismatch",
            )
        try:
            clean_ssid = validate_ssid(ssid)
            clean_bssid = validate_bssid(bssid) if bssid else ""
        except ValidationError as exc:
            raise AuthorizationError(str(exc), code="invalid_target") from exc

        now_monotonic = self._clock()
        now = datetime.now(timezone.utc).astimezone()
        token = AuthorizationToken(
            value=secrets.token_urlsafe(32),
            ssid=clean_ssid,
            bssid=clean_bssid,
            issued_at=now,
            expires_at=now + timedelta(seconds=self.ttl_seconds),
        )
        grant = _Grant(token=token, expires_at_monotonic=now_monotonic + self.ttl_seconds)
        with self._grant_lock:
            self._prune_grants(now_monotonic)
            self._grants[token.value] = grant
        return token

    # ------------------------------------------------------------------ consume
    def consume(self, token_value: str) -> AuthorizationToken:
        """Spend the token for one attempt; raises ``AuthorizationError`` on refusal."""
        with self._grant_lock:
            now = self._clock()
            grant = self._grants.get(token_value or "")
            if grant is None:
                raise AuthorizationError(
                    "This authorization is unknown, revoked, or has expired.",
                    code="unknown_token",
                )
            if grant.used:
                raise AuthorizationError(
                    "This authorization was already used. Authorize the check again.",
                    code="token_used",
                )
            if now >= grant.expires_at_monotonic:
                self._grants.pop(token_value, None)
                raise AuthorizationError(
                    "This authorization has expired. Authorize the check again.",
                    code="token_expired",
                )
            self._prune_grants(now)
            recent = self._recent_attempts(now)
            if len(recent) >= self.attempt_budget:
                raise AuthorizationError(
                    f"Attempt limit reached ({self.attempt_budget} per "
                    f"{self.attempt_window_seconds // 60} minutes). Wait before trying again.",
                    code="budget_exhausted",
                )
            if recent:
                wait = (recent[-1] + self.cooldown_seconds) - now
                if wait > 0:
                    raise AuthorizationError(
                        f"Cooldown active. Wait {math.ceil(wait)} seconds before the next attempt.",
                        code="cooldown",
                    )
            grant.used = True
            self._attempts.append(now)
            return grant.token

    def revoke(self, token_value: str) -> bool:
        with self._grant_lock:
            return self._grants.pop(token_value, None) is not None

    def peek(self, token_value: str) -> AuthorizationToken:
        """Return the token without spending it (used for pre-flight checks)."""
        with self._grant_lock:
            now = self._clock()
            grant = self._grants.get(token_value or "")
            if grant is None:
                raise AuthorizationError(
                    "This authorization is unknown, revoked, or has expired.",
                    code="unknown_token",
                )
            if grant.used:
                raise AuthorizationError(
                    "This authorization was already used. Authorize the check again.",
                    code="token_used",
                )
            if now >= grant.expires_at_monotonic:
                self._grants.pop(token_value, None)
                raise AuthorizationError(
                    "This authorization has expired. Authorize the check again.",
                    code="token_expired",
                )
            return grant.token

    # ------------------------------------------------------------------ status
    def remaining_attempts(self) -> int:
        with self._grant_lock:
            return max(0, self.attempt_budget - len(self._recent_attempts(self._clock())))

    def cooldown_remaining(self) -> float:
        with self._grant_lock:
            now = self._clock()
            recent = self._recent_attempts(now)
            if not recent:
                return 0.0
            return max(0.0, (recent[-1] + self.cooldown_seconds) - now)

    def reset_limits(self) -> None:
        """Clear attempt history (used by tests and an explicit user reset)."""
        with self._grant_lock:
            self._attempts.clear()

    def clear(self) -> None:
        with self._grant_lock:
            self._grants.clear()
            self._attempts.clear()

    # ------------------------------------------------------------------ helpers
    def _recent_attempts(self, now: float) -> list[float]:
        cutoff = now - self.attempt_window_seconds
        self._attempts = [stamp for stamp in self._attempts if stamp > cutoff]
        return self._attempts

    def _prune_grants(self, now: float) -> None:
        expired = [
            value
            for value, grant in self._grants.items()
            if grant.expires_at_monotonic <= now
        ]
        for value in expired:
            self._grants.pop(value, None)
