"""Read-only enumeration of this user's saved Windows Wi-Fi profiles.

Only metadata is handled here. Passwords are fetched one at a time by
:mod:`core.password_recovery` and are never stored by this service.
"""

from __future__ import annotations

from core.models import CurrentConnection, SavedProfile, security_from_text
from core.network_manager import NetworkManager


class SavedProfileService:
    def __init__(self, manager: NetworkManager) -> None:
        self._manager = manager

    def list_profiles(self) -> list[SavedProfile]:
        rows = self._manager.list_profiles()
        current = self._safe_current()
        cleaned: list[SavedProfile] = []
        for row in rows:
            name = (row.name or "").strip()
            if not name:
                continue
            security = row.security
            if security.value == "Unknown" and row.authentication:
                security = security_from_text(row.authentication)
            cleaned.append(
                SavedProfile(
                    name=name,
                    authentication=row.authentication or "Unknown",
                    encryption=row.encryption or "Unknown",
                    security=security,
                    has_password=row.has_password,
                    is_connected=bool(
                        current
                        and (
                            current.profile_name == name
                            or current.ssid == name
                            or row.is_connected
                        )
                    ),
                )
            )
        cleaned.sort(key=lambda profile: (not profile.is_connected, profile.name.casefold()))
        return cleaned

    def count(self) -> int:
        return len(self.list_profiles())

    def find(self, name: str) -> SavedProfile | None:
        target = (name or "").casefold()
        return next(
            (profile for profile in self.list_profiles() if profile.name.casefold() == target),
            None,
        )

    def summary(self) -> dict[str, int]:
        profiles = self.list_profiles()
        return {
            "total": len(profiles),
            "with_password": sum(1 for profile in profiles if profile.has_password is True),
            "without_password": sum(1 for profile in profiles if profile.has_password is False),
            "unknown_password": sum(1 for profile in profiles if profile.has_password is None),
            "connected": sum(1 for profile in profiles if profile.is_connected),
        }

    def _safe_current(self) -> CurrentConnection | None:
        try:
            return self._manager.current_connection()
        except Exception:
            return None
