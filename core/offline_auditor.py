"""Offline password-policy auditing.

This module deliberately has **no** WLAN backend, manager or process reference.
It cannot authenticate against anything: it only scores candidate strings and
turns the aggregate into recommendations. That isolation is enforced by tests.

Candidates are not included in reports, messages or progress events.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

from core.models import AuditMode, AuditReport, AuditStatus
from utils.validators import ValidationError, validate_wpa_key

WEAK_SCORE_THRESHOLD = 50
POLICY_MIN_LENGTH = 12

_COMMON_PASSWORDS = frozenset(
    {
        "12345678",
        "123456789",
        "1234567890",
        "password",
        "password1",
        "password123",
        "qwerty123",
        "qwertyuiop",
        "letmein",
        "welcome",
        "welcome1",
        "admin123",
        "iloveyou",
        "abc12345",
        "football",
        "monkey123",
        "dragon123",
        "sunshine",
        "princess",
        "trustno1",
        "changeme",
        "wifi1234",
        "internet",
    }
)

_KEYBOARD_PATTERNS = (
    "qwerty",
    "asdf",
    "zxcv",
    "1234",
    "4321",
    "abcd",
    "0000",
    "1111",
)
_SEQUENCE_RE = re.compile(r"(?:0123|1234|2345|3456|4567|5678|6789|abcd|bcde|cdef)")
_REPEAT_RE = re.compile(r"(.)\1{3,}")
_YEAR_RE = re.compile(r"(?:19|20)\d{2}")


@dataclass(frozen=True)
class CandidateAssessment:
    length: int
    score: int
    weak: bool
    reasons: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        if self.score >= 75:
            return "Strong"
        if self.score >= WEAK_SCORE_THRESHOLD:
            return "Moderate"
        return "Weak"


def score_candidate(candidate: str) -> CandidateAssessment:
    """Deterministic heuristic score in 0..100. No candidate is stored."""
    text = candidate or ""
    length = len(text)
    reasons: list[str] = []
    score = 0

    if length >= 8:
        score += 20
    if length >= POLICY_MIN_LENGTH:
        score += 15
    if length >= 16:
        score += 15

    has_lower = any(char.islower() for char in text)
    has_upper = any(char.isupper() for char in text)
    has_digit = any(char.isdigit() for char in text)
    has_symbol = any(not char.isalnum() for char in text)
    classes = sum((has_lower, has_upper, has_digit, has_symbol))
    score += classes * 8
    if classes >= 3 and length >= POLICY_MIN_LENGTH:
        score += 10

    lowered = text.casefold()
    if lowered in _COMMON_PASSWORDS:
        score = min(score, 10)
        reasons.append("common password")
    elif any(common in lowered for common in _COMMON_PASSWORDS if len(common) >= 8):
        score -= 20
        reasons.append("contains a common password")

    if text.isdigit():
        score -= 15
        reasons.append("digits only")
    if _REPEAT_RE.search(text):
        score -= 20
        reasons.append("repeated characters")
    if _SEQUENCE_RE.search(lowered):
        score -= 10
        reasons.append("keyboard/number sequence")
    if any(pattern in lowered for pattern in _KEYBOARD_PATTERNS):
        score -= 10
        reasons.append("keyboard pattern")
    if _YEAR_RE.search(text):
        score -= 5
        reasons.append("contains a year")

    if length < 8:
        reasons.append("shorter than WPA minimum")
    elif length < POLICY_MIN_LENGTH:
        reasons.append("shorter than 12 characters")

    score = max(0, min(100, score))
    return CandidateAssessment(
        length=length, score=score, weak=score < WEAK_SCORE_THRESHOLD, reasons=tuple(reasons)
    )


class OfflineAuditor:
    """Scores an iterable of candidate strings. Constructors stay parameter-free."""

    def audit(
        self,
        candidates,
        *,
        target_ssid: str = "",
        target_bssid: str = "",
        context=None,
        progress_every: int = 5_000,
    ) -> AuditReport:
        started = datetime.now(timezone.utc).astimezone()
        analyzed = 0
        valid = 0
        weak = 0
        invalid = 0
        scores: list[int] = []
        class_coverage = {"lower": 0, "upper": 0, "digit": 0, "symbol": 0}
        common_found = False
        min_valid_length: int | None = None

        for candidate in candidates:
            analyzed += 1
            if analyzed % max(1, int(progress_every)) == 0:
                _progress(context, analyzed, valid, weak)
            if analyzed % 1_000 == 0:
                _check_cancelled(context)

            text = candidate if isinstance(candidate, str) else str(candidate)
            try:
                validate_wpa_key(text)
            except ValidationError:
                invalid += 1
                continue

            valid += 1
            assessment = score_candidate(text)
            scores.append(assessment.score)
            if assessment.weak:
                weak += 1
            if "common password" in assessment.reasons:
                common_found = True
            min_valid_length = (
                assessment.length
                if min_valid_length is None
                else min(min_valid_length, assessment.length)
            )
            class_coverage["lower"] += int(any(char.islower() for char in text))
            class_coverage["upper"] += int(any(char.isupper() for char in text))
            class_coverage["digit"] += int(any(char.isdigit() for char in text))
            class_coverage["symbol"] += int(any(not char.isalnum() for char in text))

        _check_cancelled(context)
        ended = datetime.now(timezone.utc).astimezone()
        report = AuditReport(
            target_ssid=target_ssid or "",
            target_bssid=target_bssid or "",
            audit_type=AuditMode.OFFLINE,
            authorized=False,
            started_at=started,
            ended_at=ended,
            candidates_analyzed=analyzed,
            valid_candidates=valid,
            weak_candidates=weak,
            invalid_candidates=invalid,
            status=AuditStatus.COMPLETED,
            message=(
                f"Analyzed {analyzed:,} candidates offline. No network connection was attempted."
            ),
        )
        report.recommendations = _recommendations(
            valid=valid,
            weak=weak,
            invalid=invalid,
            scores=scores,
            class_coverage=class_coverage,
            common_found=common_found,
            min_valid_length=min_valid_length,
        )
        _progress(context, analyzed, valid, weak, done=True)
        return report


def _recommendations(
    *,
    valid: int,
    weak: int,
    invalid: int,
    scores: list[int],
    class_coverage: dict[str, int],
    common_found: bool,
    min_valid_length: int | None,
) -> list[str]:
    tips: list[str] = []
    if valid == 0:
        tips.append(
            "None of the candidates meet the WPA passphrase rules (8-63 printable "
            "characters or 64 hex digits)."
        )
        return tips

    weak_ratio = weak / valid
    if weak_ratio >= 0.5:
        tips.append(
            "Most candidates scored weak. Prefer long passphrases (12+ characters) "
            "with mixed case, digits and symbols."
        )
    if common_found:
        tips.append("Remove common passwords and variants of 'password' or 'welcome'.")
    if min_valid_length is not None and min_valid_length < POLICY_MIN_LENGTH:
        tips.append("Short passphrases are faster to guess; set a 12-character minimum.")
    if scores and sum(scores) / len(scores) >= 70:
        tips.append("The candidate set is generally strong; keep it unique per network.")
    if invalid:
        tips.append(
            f"{invalid:,} candidates were skipped because they are not valid WPA passphrases."
        )

    for label, message in (
        ("lower", "Add lowercase letters to increase the search space."),
        ("upper", "Add uppercase letters to increase the search space."),
        ("digit", "Add digits to increase the search space."),
        ("symbol", "Add symbols to increase the search space."),
    ):
        if class_coverage.get(label, 0) == 0:
            tips.append(message)

    if not tips:
        tips.append("No obvious policy problems were found in this candidate set.")
    return tips


def _check_cancelled(context) -> None:
    check = getattr(context, "check_cancelled", None)
    if callable(check):
        check()


def _progress(context, analyzed: int, valid: int, weak: int, *, done: bool = False) -> None:
    progress = getattr(context, "progress", None)
    if not callable(progress):
        return
    message = (
        f"Offline analysis complete: {valid:,} valid, {weak:,} weak."
        if done
        else f"Analyzed {analyzed:,} candidates…"
    )
    progress(message, current=analyzed)
