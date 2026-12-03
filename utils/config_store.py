"""Atomic, corruption-tolerant JSON configuration persistence."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from config import AppConfig
from utils import paths

CORRUPT_SUFFIX = ".corrupt"


class ConfigStore:
    """Loads and saves :class:`AppConfig` without ever trusting user JSON blindly."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else paths.default_config_path()
        self.last_error: str | None = None

    def load(self) -> AppConfig:
        self.last_error = None
        if not self.path.exists():
            return AppConfig()
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("configuration root must be a JSON object")
            return AppConfig.from_dict(data)
        except (OSError, ValueError, TypeError) as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            self._quarantine()
            return AppConfig()

    def save(self, config: AppConfig) -> None:
        """Write atomically so a crash cannot leave a half-written config."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(config.validated().to_dict(), indent=2) + "\n"
        fd, temp_name = tempfile.mkstemp(
            prefix=".config-", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def reset(self) -> AppConfig:
        config = AppConfig()
        self.save(config)
        return config

    def _quarantine(self) -> None:
        """Keep the broken file for diagnosis instead of silently deleting it."""
        try:
            target = self.path.with_suffix(self.path.suffix + CORRUPT_SUFFIX)
            if target.exists():
                target.unlink()
            os.replace(self.path, target)
        except OSError:
            pass
