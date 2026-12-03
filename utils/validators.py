"""Input validation shared by the UI and the services.

Validation is deliberately conservative: reject control characters, cap sizes and
require plausible Windows Wi-Fi field shapes. Nothing here touches the network.
"""

from __future__ import annotations

import re
from pathlib import Path

SSID_MAX_BYTES = 32
PROFILE_NAME_MAX = 63
WPA_MIN_LENGTH = 8
WPA_MAX_LENGTH = 63
CANDIDATE_MAX_LENGTH = 256
GENERATOR_MAX_LENGTH = 64

_BSSID_RE = re.compile(r"^(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")
_HEX64_RE = re.compile(r"^[0-9A-Fa-f]{64}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class ValidationError(ValueError):
    """Raised when user input cannot be used safely."""


def _has_control(value: str) -> bool:
    return bool(_CONTROL_RE.search(value))


def validate_ssid(ssid: str, *, allow_hidden: bool = False) -> str:
    """SSIDs are 1..32 bytes; Windows stores them as UTF-8-ish byte strings."""
    if ssid is None:
        raise ValidationError("SSID is required.")
    if not isinstance(ssid, str):
        raise ValidationError("SSID must be text.")
    if ssid == "":
        if allow_hidden:
            return ssid
        raise ValidationError("SSID cannot be empty.")
    if _has_control(ssid):
        raise ValidationError("SSID contains control characters.")
    if len(ssid.encode("utf-8")) > SSID_MAX_BYTES:
        raise ValidationError(f"SSID exceeds {SSID_MAX_BYTES} bytes.")
    return ssid


def validate_wpa_key(key: str) -> str:
    """Accept a WPA/WPA2 passphrase (8-63 printable) or a 64-char hex PSK."""
    if key is None:
        raise ValidationError("Password is required.")
    if not isinstance(key, str):
        raise ValidationError("Password must be text.")
    if key == "":
        raise ValidationError("Password cannot be empty.")
    if _HEX64_RE.match(key):
        return key
    if not WPA_MIN_LENGTH <= len(key) <= WPA_MAX_LENGTH:
        raise ValidationError(
            f"WPA passphrase must be {WPA_MIN_LENGTH}-{WPA_MAX_LENGTH} characters."
        )
    if any(ord(char) < 32 or ord(char) > 126 for char in key):
        raise ValidationError("WPA passphrase must use printable ASCII characters.")
    return key


def validate_password_candidate(candidate: str) -> str:
    """Dictionary/generator line validation (looser than a WPA passphrase)."""
    if not isinstance(candidate, str):
        raise ValidationError("Candidate must be text.")
    if candidate == "":
        raise ValidationError("Candidate cannot be empty.")
    if len(candidate) > CANDIDATE_MAX_LENGTH:
        raise ValidationError(f"Candidate exceeds {CANDIDATE_MAX_LENGTH} characters.")
    if _has_control(candidate):
        raise ValidationError("Candidate contains control characters.")
    return candidate


def validate_length_settings(
    minimum: int, maximum: int, fixed: int | None = None
) -> tuple[int, int]:
    """Return a normalised (min, max) pair for the generator."""
    try:
        low = int(minimum)
        high = int(maximum)
        fixed_value = int(fixed) if fixed not in (None, "") else None
    except (TypeError, ValueError) as exc:
        raise ValidationError("Lengths must be whole numbers.") from exc
    if fixed_value is not None:
        if not 1 <= fixed_value <= GENERATOR_MAX_LENGTH:
            raise ValidationError(f"Fixed length must be 1-{GENERATOR_MAX_LENGTH}.")
        return fixed_value, fixed_value
    if not 1 <= low <= GENERATOR_MAX_LENGTH or not 1 <= high <= GENERATOR_MAX_LENGTH:
        raise ValidationError(f"Lengths must be between 1 and {GENERATOR_MAX_LENGTH}.")
    if low > high:
        raise ValidationError("Minimum length cannot exceed maximum length.")
    return low, high


def validate_bssid(bssid: str) -> str:
    if not isinstance(bssid, str) or not _BSSID_RE.match(bssid.strip()):
        raise ValidationError("BSSID must look like AA:BB:CC:DD:EE:FF.")
    return bssid.strip().upper()


def validate_profile_name(name: str) -> str:
    """Profile names are XML text and later passed as one argv entry to netsh."""
    if not isinstance(name, str) or not name.strip():
        raise ValidationError("Profile name is required.")
    if len(name) > PROFILE_NAME_MAX:
        raise ValidationError(f"Profile name exceeds {PROFILE_NAME_MAX} characters.")
    if _has_control(name):
        raise ValidationError("Profile name contains control characters.")
    return name


def validate_import_file(
    path: str | Path,
    *,
    max_bytes: int,
    suffixes: tuple[str, ...] = (".txt",),
) -> Path:
    candidate = Path(path)
    if not candidate.exists():
        raise ValidationError("File does not exist.")
    if not candidate.is_file():
        raise ValidationError("Path is not a file.")
    if suffixes and candidate.suffix.lower() not in suffixes:
        raise ValidationError(f"Only {', '.join(suffixes)} files are supported.")
    try:
        size = candidate.stat().st_size
    except OSError as exc:
        raise ValidationError(f"Cannot read file information: {exc}") from exc
    if size <= 0:
        raise ValidationError("File is empty.")
    if size > max_bytes:
        raise ValidationError(f"File is larger than {max_bytes // (1024 * 1024)} MB.")
    return candidate


def validate_export_path(path: str | Path, *, default_suffix: str = ".txt") -> Path:
    candidate = Path(path)
    if candidate.suffix == "":
        candidate = candidate.with_suffix(default_suffix)
    if candidate.suffix.lower() != default_suffix.lower():
        raise ValidationError(f"Export file must use the {default_suffix} extension.")
    if candidate.exists() and candidate.is_dir():
        raise ValidationError("Export path points to a directory.")
    if not candidate.parent.exists():
        raise ValidationError("Export folder does not exist.")
    return candidate


def sanitize_filename(value: str, *, fallback: str = "wifi-explorer") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._")
    return cleaned[:64] or fallback
