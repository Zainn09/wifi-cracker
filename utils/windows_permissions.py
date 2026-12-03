"""Windows platform checks used to fail clearly instead of crashing mysteriously."""

from __future__ import annotations

import ctypes
import getpass
import os
import sys
from dataclasses import dataclass


class UnsupportedPlatformError(RuntimeError):
    pass


def is_windows() -> bool:
    return sys.platform.startswith("win")


def require_windows() -> None:
    if not is_windows():
        raise UnsupportedPlatformError(
            "WiFi Explorer uses the Windows WLAN API and only runs on Windows 10/11."
        )


def is_admin() -> bool:
    if not is_windows():
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def current_user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return os.environ.get("USERNAME", "user")


def wlanapi_available() -> bool:
    if not is_windows():
        return False
    try:
        ctypes.WinDLL("wlanapi.dll")
        return True
    except OSError:
        return False


@dataclass(frozen=True)
class PlatformInfo:
    windows: bool
    admin: bool
    user: str
    wlanapi: bool
    python: str

    @property
    def summary(self) -> str:
        api = "WLAN API ready" if self.wlanapi else "WLAN API unavailable"
        rights = "administrator" if self.admin else "standard user"
        return f"{api} · {rights}"


def platform_info() -> PlatformInfo:
    return PlatformInfo(
        windows=is_windows(),
        admin=is_admin(),
        user=current_user(),
        wlanapi=wlanapi_available(),
        python=sys.version.split()[0],
    )
