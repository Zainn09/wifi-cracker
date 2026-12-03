"""Application-wide constants and validated configuration model."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any

APP_NAME = "WiFi Explorer"
APP_VERSION = "1.0.0"
APP_TAGLINE = "Discover, recover and audit Wi-Fi on your own machine"

MIN_WINDOW_WIDTH = 1100
MIN_WINDOW_HEIGHT = 700
DEFAULT_WINDOW_WIDTH = 1280
DEFAULT_WINDOW_HEIGHT = 800

MIN_SCAN_INTERVAL_SECONDS = 15
DEFAULT_SCAN_INTERVAL_SECONDS = 30
MAX_SCAN_INTERVAL_SECONDS = 600

CLIPBOARD_CLEAR_OPTIONS = (0, 15, 30, 60, 120)
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")

MAX_GENERATOR_CANDIDATES = 5_000_000
MAX_DICTIONARY_BYTES = 200 * 1024 * 1024
PREVIEW_LINES = 200

AUTHORIZATION_TTL_SECONDS = 30 * 60
LIVE_ATTEMPT_COOLDOWN_SECONDS = 30
LIVE_ATTEMPT_BUDGET = 5
LIVE_ATTEMPT_WINDOW_SECONDS = 10 * 60
LIVE_VERIFY_TIMEOUT_SECONDS = 25

APP_DATA_VERSION = 1


@dataclass
class AppConfig:
    """Mutable user preferences. Never contains credentials or passwords."""

    version: int = APP_DATA_VERSION
    appearance: str = "dark"
    auto_scan: bool = False
    scan_interval_seconds: int = DEFAULT_SCAN_INTERVAL_SECONDS
    log_level: str = "INFO"
    clipboard_clear_seconds: int = 30
    max_generator_candidates: int = MAX_GENERATOR_CANDIDATES
    confirm_large_exports: bool = True
    window_geometry: str = ""
    last_page: str = "dashboard"

    def validated(self) -> AppConfig:
        """Clamp/repair values so a hand-edited file cannot break the app."""
        self.version = _as_int(self.version, APP_DATA_VERSION, 1, 999)
        if self.appearance not in ("dark", "light", "system"):
            self.appearance = "dark"
        self.auto_scan = _as_bool(self.auto_scan, False)
        self.scan_interval_seconds = _as_int(
            self.scan_interval_seconds,
            DEFAULT_SCAN_INTERVAL_SECONDS,
            MIN_SCAN_INTERVAL_SECONDS,
            MAX_SCAN_INTERVAL_SECONDS,
        )
        if self.log_level not in LOG_LEVELS:
            self.log_level = "INFO"
        self.clipboard_clear_seconds = _as_int(self.clipboard_clear_seconds, 30, 0, 3600)
        self.max_generator_candidates = _as_int(
            self.max_generator_candidates, MAX_GENERATOR_CANDIDATES, 1, 100_000_000
        )
        self.confirm_large_exports = _as_bool(self.confirm_large_exports, True)
        self.window_geometry = str(self.window_geometry or "")[:64]
        allowed_pages = {
            "dashboard",
            "networks",
            "passwords",
            "generator",
            "audit",
            "logs",
            "settings",
            "about",
        }
        if self.last_page not in allowed_pages:
            self.last_page = "dashboard"
        return self

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        known = {f.name for f in fields(cls)}
        filtered = {k: v for k, v in (data or {}).items() if k in known}
        return cls(**filtered).validated()

    def copy(self) -> AppConfig:
        return AppConfig.from_dict(self.to_dict())


DEFAULT_CONFIG: dict[str, Any] = AppConfig().to_dict()


def _as_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(value, (int, float)):
        return bool(value)
    return default
