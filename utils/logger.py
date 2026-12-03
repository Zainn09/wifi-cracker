"""Activity logging with an in-memory buffer, rotating file and secret redaction.

Passwords and other sensitive values must never reach the buffer, the listeners or
the log file. Redaction is applied centrally here, not left to callers.
"""

from __future__ import annotations

import logging
import re
import threading
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from utils import paths

CATEGORIES = (
    "SYSTEM",
    "SCAN",
    "PROFILES",
    "RECOVERY",
    "GENERATOR",
    "DICTIONARY",
    "AUDIT",
    "SECURITY",
    "UI",
)
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
_STATUS_BY_LEVEL = {"DEBUG": "info", "INFO": "info", "WARNING": "warning", "ERROR": "error"}

_LOG_FILE_NAME = "wifi_explorer.log"
_MAX_BYTES = 2 * 1024 * 1024
_BACKUP_COUNT = 5

_SENSITIVE_PATTERNS = (
    re.compile(r"(?i)(key\s*content|keymaterial|passphrase|password|psk|secret)\s*[:=]\s*\S+"),
    re.compile(r"(?i)\bkey\s+material\b\s*[:=]?\s*\S+"),
    re.compile(r"(?is)<keyMaterial>.*?</keyMaterial>"),
    re.compile(r"(?i)(wlan key)\s+\S+"),
)
_MASK = "••••••••"


@dataclass(frozen=True)
class LogEntry:
    timestamp: datetime
    level: str
    category: str
    status: str
    message: str
    detail: str = ""

    def as_line(self) -> str:
        stamp = self.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        detail = f" | {self.detail}" if self.detail else ""
        return f"{stamp} [{self.level:<7}] [{self.category:<10}] {self.message}{detail}"

    def as_dict(self) -> dict[str, str]:
        return {
            "timestamp": self.timestamp.isoformat(timespec="seconds"),
            "level": self.level,
            "category": self.category,
            "status": self.status,
            "message": self.message,
            "detail": self.detail,
        }


def redact(text: str) -> str:
    """Remove credential-shaped substrings from arbitrary text."""
    if not text:
        return text
    cleaned = text
    for pattern in _SENSITIVE_PATTERNS:
        cleaned = pattern.sub(lambda m: _mask_match(m.group(0)), cleaned)
    return cleaned


def _mask_match(matched: str) -> str:
    # Preserve the label but never the value.
    for separator in (":", "="):
        if separator in matched:
            label = matched.split(separator, 1)[0]
            return f"{label}{separator} {_MASK}"
    if matched.lower().startswith("<keymaterial"):
        return f"<keyMaterial>{_MASK}</keyMaterial>"
    return _MASK


class _RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(str(record.msg))
        detail = getattr(record, "detail", "")
        if detail:
            record.detail = redact(str(detail))
        return True


class _FileFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        detail = getattr(record, "detail", "")
        suffix = f" | {detail}" if detail else ""
        return (
            f"{self.formatTime(record, '%Y-%m-%d %H:%M:%S')} "
            f"[{record.levelname:<7}] [{getattr(record, 'category', 'SYSTEM'):<10}] "
            f"{record.getMessage()}{suffix}"
        )


class ActivityLogger:
    """Thread-safe activity logger; listeners are notified for live UI updates."""

    def __init__(
        self,
        log_dir: Path | None = None,
        *,
        max_entries: int = 2000,
        min_level: str = "INFO",
        file_logging: bool = True,
    ) -> None:
        self._entries: deque[LogEntry] = deque(maxlen=max_entries)
        self._listeners: list[Callable[[LogEntry], None]] = []
        self._secrets: set[str] = set()
        self._lock = threading.RLock()
        self._min_level = min_level.upper() if min_level.upper() in LEVELS else "INFO"
        self._handler: RotatingFileHandler | None = None
        self._log_path: Path | None = None
        if file_logging:
            try:
                directory = Path(log_dir) if log_dir else paths.logs_dir()
                directory.mkdir(parents=True, exist_ok=True)
                self._log_path = directory / _LOG_FILE_NAME
                handler = RotatingFileHandler(
                    self._log_path, maxBytes=_MAX_BYTES, backupCount=_BACKUP_COUNT, encoding="utf-8"
                )
                handler.setLevel(logging.DEBUG)
                handler.setFormatter(_FileFormatter())
                handler.addFilter(_RedactingFilter())
                self._handler = handler
            except OSError:
                self._handler = None

    # ------------------------------------------------------------------ public
    def add_listener(self, callback: Callable[[LogEntry], None]) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[LogEntry], None]) -> None:
        with self._lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def set_min_level(self, level: str) -> None:
        with self._lock:
            self._min_level = level.upper() if level.upper() in LEVELS else "INFO"

    def protect_secret(self, value: str | None) -> None:
        """Register a literal secret so it is masked if it ever appears in text."""
        if not value or len(value) < 4:
            return
        with self._lock:
            self._secrets.add(value)
            while len(self._secrets) > 100:
                self._secrets.pop()

    def forget_secrets(self) -> None:
        with self._lock:
            self._secrets.clear()

    def log(
        self,
        category: str,
        message: str,
        *,
        level: str = "INFO",
        detail: str | None = None,
        status: str | None = None,
    ) -> LogEntry | None:
        level = level.upper()
        if level not in LEVELS:
            level = "INFO"
        if LEVELS.index(level) < LEVELS.index(self._min_level):
            return None
        category = category.upper() if category.upper() in CATEGORIES else "SYSTEM"
        clean_message = self._redact_all(message)
        clean_detail = self._redact_all(detail or "")
        entry = LogEntry(
            timestamp=datetime.now(),
            level=level,
            category=category,
            status=status or _STATUS_BY_LEVEL[level],
            message=clean_message,
            detail=clean_detail,
        )
        with self._lock:
            self._entries.append(entry)
            self._write_file(entry)
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(entry)
            except Exception:  # a broken listener must not break logging
                pass
        return entry

    def debug(self, category: str, message: str, **kwargs) -> LogEntry | None:
        return self.log(category, message, level="DEBUG", **kwargs)

    def warning(self, category: str, message: str, **kwargs) -> LogEntry | None:
        return self.log(category, message, level="WARNING", **kwargs)

    def error(self, category: str, message: str, **kwargs) -> LogEntry | None:
        return self.log(category, message, level="ERROR", **kwargs)

    def success(self, category: str, message: str, **kwargs) -> LogEntry | None:
        kwargs.setdefault("status", "success")
        return self.log(category, message, **kwargs)

    def entries(self) -> list[LogEntry]:
        with self._lock:
            return list(self._entries)

    def filter(
        self,
        *,
        category: str | None = None,
        level: str | None = None,
        search: str | None = None,
    ) -> list[LogEntry]:
        needle = (search or "").strip().lower()
        category = (category or "").upper() or None
        level = (level or "").upper() or None
        with self._lock:
            items = list(self._entries)
        result = []
        for entry in items:
            if category and entry.category != category:
                continue
            if level and entry.level != level:
                continue
            if needle and needle not in entry.as_line().lower():
                continue
            result.append(entry)
        return result

    def clear(self, *, clear_file: bool = True) -> None:
        with self._lock:
            self._entries.clear()
            if clear_file and self._log_path:
                try:
                    if self._handler:
                        self._handler.close()
                    self._log_path.write_text("", encoding="utf-8")
                except OSError:
                    pass
                finally:
                    self._reopen_handler()

    def export(self, target: Path, entries: Iterable[LogEntry] | None = None) -> int:
        rows = list(entries) if entries is not None else self.entries()
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="\n") as handle:
            for entry in rows:
                handle.write(entry.as_line() + "\n")
        return len(rows)

    def log_file_path(self) -> Path | None:
        return self._log_path

    def close(self) -> None:
        with self._lock:
            if self._handler:
                self._handler.close()
                self._handler = None

    # ----------------------------------------------------------------- private
    def _reopen_handler(self) -> None:
        if not self._log_path:
            return
        try:
            handler = RotatingFileHandler(
                self._log_path, maxBytes=_MAX_BYTES, backupCount=_BACKUP_COUNT, encoding="utf-8"
            )
            handler.setFormatter(_FileFormatter())
            handler.addFilter(_RedactingFilter())
            self._handler = handler
        except OSError:
            self._handler = None

    def _write_file(self, entry: LogEntry) -> None:
        if not self._handler:
            return
        try:
            record = logging.LogRecord(
                name="wifi_explorer",
                level=getattr(logging, entry.level, logging.INFO),
                pathname=__file__,
                lineno=0,
                msg=entry.message,
                args=(),
                exc_info=None,
            )
            record.category = entry.category
            record.detail = entry.detail
            self._handler.handle(record)
        except (OSError, ValueError):
            pass

    def _redact_all(self, text: str) -> str:
        cleaned = redact(text)
        with self._lock:
            secrets = sorted(self._secrets, key=len, reverse=True)
        for secret in secrets:
            if secret in cleaned:
                cleaned = cleaned.replace(secret, _MASK)
        return cleaned


_logger: ActivityLogger | None = None
_logger_lock = threading.Lock()


def get_logger() -> ActivityLogger:
    global _logger
    with _logger_lock:
        if _logger is None:
            _logger = ActivityLogger()
        return _logger


def configure_logger(log_dir: Path | None = None, min_level: str = "INFO") -> ActivityLogger:
    """Replace the process-wide logger (used at startup and in tests)."""
    global _logger
    with _logger_lock:
        if _logger is not None:
            _logger.close()
        _logger = ActivityLogger(log_dir=log_dir, min_level=min_level)
    return _logger
