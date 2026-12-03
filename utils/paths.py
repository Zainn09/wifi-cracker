"""Filesystem locations for source and frozen (PyInstaller) runs."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "WiFiExplorer"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def project_root() -> Path:
    """Directory containing main.py during a source checkout."""
    if is_frozen():
        bundle = getattr(sys, "_MEIPASS", None)
        if bundle:
            return Path(bundle)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def runtime_root() -> Path:
    """Writable root: repo directory in source runs, %LOCALAPPDATA% when frozen."""
    if is_frozen():
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / APP_DIR_NAME
    return project_root()


def data_dir(create: bool = True) -> Path:
    path = runtime_root() / "data"
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def default_config_path() -> Path:
    return data_dir() / "config.json"


def logs_dir(create: bool = True) -> Path:
    path = runtime_root() / "logs"
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def resource_path(*parts: str) -> Path:
    """Resolve a read-only bundled resource (assets, example data)."""
    return project_root().joinpath(*parts)


def bundled_config_example() -> Path:
    return resource_path("data", "config.example.json")
