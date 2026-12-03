"""Backend contract and an in-memory fake used by tests and the GUI smoke test.

Every OS interaction goes through this Protocol, so the whole application can be
exercised without a wireless adapter or elevated rights.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Protocol, runtime_checkable

from core.models import AdapterInfo, CurrentConnection, SavedProfile, SecurityType, WifiNetwork
from core.profile_xml import build_profile_xml, parse_profile_xml


class BackendError(RuntimeError):
    """Base class for recoverable WLAN backend failures."""


class WlanUnavailableError(BackendError):
    """No usable wireless interface or WLAN service."""


class PermissionDeniedError(BackendError):
    """Windows refused access (often an admin-only profile/operation)."""


class ProfileNotFoundError(BackendError):
    pass


class NoKeyAvailableError(BackendError):
    pass


class UnsupportedSecurityError(BackendError):
    pass


@runtime_checkable
class WlanBackend(Protocol):
    name: str

    def list_interfaces(self) -> list[AdapterInfo]: ...

    def scan_networks(self, interface_guid: str) -> list[WifiNetwork]: ...

    def current_connection(self, interface_guid: str) -> CurrentConnection | None: ...

    def list_profiles(self, interface_guid: str) -> list[SavedProfile]: ...

    def get_profile_xml(
        self, interface_guid: str, profile_name: str, *, plaintext: bool = False
    ) -> str: ...

    def get_profile_key(self, interface_guid: str, profile_name: str) -> str | None: ...

    def set_profile(self, interface_guid: str, xml: str, *, overwrite: bool = False) -> None: ...

    def delete_profile(self, interface_guid: str, profile_name: str) -> None: ...

    def connect(
        self, interface_guid: str, ssid: str, profile_name: str, bssid: str = ""
    ) -> None: ...

    def disconnect(self, interface_guid: str) -> None: ...

    def close(self) -> None: ...


class FakeWlanBackend:
    """Deterministic backend for tests. Never touches the operating system."""

    name = "fake"

    def __init__(
        self,
        *,
        interfaces: list[AdapterInfo] | None = None,
        networks: list[WifiNetwork] | None = None,
        profiles: dict[str, str | None] | None = None,
        current: CurrentConnection | None = None,
    ) -> None:
        self.interfaces = interfaces or [
            AdapterInfo(guid="{FAKE-GUID}", name="Wi-Fi", description="Fake Wi-Fi Adapter")
        ]
        for adapter in self.interfaces:
            if adapter.state == "unknown":
                adapter.state = "connected" if current else "disconnected"
                adapter.is_connected = current is not None
        self._networks = networks or []
        self._profiles: dict[str, str | None] = dict(profiles or {})
        self._profile_ssids_map: dict[str, str] = {}
        self._current = current
        if self._current:
            self.interfaces[0].state = "connected"
            self.interfaces[0].is_connected = True
        self.connect_behavior = "success"
        self.expected_keys: dict[str, set[str]] = {}
        self.set_profile_error: str | None = None
        self.connect_error: str | None = None
        self.connect_calls: list[tuple[str, str]] = []
        self.set_profile_calls: list[str] = []
        self.delete_profile_calls: list[str] = []
        self.disconnect_calls = 0
        self.closed = False
        self._temp_profiles: dict[str, str] = {}

    # ----------------------------------------------------------------- helpers
    def add_profile(self, name: str, key: str | None, *, ssid: str | None = None) -> None:
        self._profiles[name] = key
        if ssid is not None:
            self._profile_ssids[name] = ssid

    @property
    def _profile_ssids(self) -> dict[str, str]:
        return self._profile_ssids_map

    def set_connected(self, ssid: str, bssid: str = "") -> None:
        for network in self._networks:
            network.is_connected = network.ssid == ssid and (not bssid or network.bssid == bssid)
        match = next((n for n in self._networks if n.ssid == ssid), None)
        self._current = CurrentConnection(
            ssid=ssid,
            bssid=bssid or (match.bssid if match else ""),
            signal_percent=match.signal_percent if match else 0,
            authentication=match.authentication if match else "",
            security=match.security if match else SecurityType.UNKNOWN,
        )
        if self.interfaces:
            self.interfaces[0].state = "connected"
            self.interfaces[0].is_connected = True

    def set_disconnected(self) -> None:
        self._current = None
        for network in self._networks:
            network.is_connected = False
        if self.interfaces:
            self.interfaces[0].state = "disconnected"
            self.interfaces[0].is_connected = False

    # ------------------------------------------------------------------ contract
    def list_interfaces(self) -> list[AdapterInfo]:
        return list(self.interfaces)

    def scan_networks(self, interface_guid: str) -> list[WifiNetwork]:
        connected_ssid = self._current.ssid if self._current else None
        connected_bssid = self._current.bssid if self._current else None
        result = []
        for network in self._networks:
            copy = replace(network)
            copy.is_connected = copy.ssid == connected_ssid and (
                not connected_bssid or copy.bssid == connected_bssid or copy.bssid == ""
            )
            result.append(copy)
        return result

    def current_connection(self, interface_guid: str) -> CurrentConnection | None:
        return self._current

    def list_profiles(self, interface_guid: str) -> list[SavedProfile]:
        rows = []
        for name, key in self._profiles.items():
            ssid = self._profile_ssids.get(name, name)
            auth = "WPA2-Personal" if key else "Open"
            connected = bool(self._current and self._current.ssid == ssid)
            rows.append(
                SavedProfile(
                    name=name,
                    authentication=auth,
                    encryption="CCMP" if key else "None",
                    has_password=bool(key),
                    is_connected=connected,
                )
            )
        return sorted(rows, key=lambda item: item.name.lower())

    def get_profile_xml(
        self, interface_guid: str, profile_name: str, *, plaintext: bool = False
    ) -> str:
        if profile_name not in self._profiles:
            raise ProfileNotFoundError(profile_name)
        key = self._profiles[profile_name]
        ssid = self._profile_ssids.get(profile_name, profile_name)
        if not key:
            return build_profile_xml(ssid, "", profile_name=profile_name, authentication="open")
        return build_profile_xml(ssid, key, profile_name=profile_name)

    def get_profile_key(self, interface_guid: str, profile_name: str) -> str | None:
        if profile_name not in self._profiles:
            raise ProfileNotFoundError(profile_name)
        return self._profiles[profile_name]

    def set_profile(self, interface_guid: str, xml: str, *, overwrite: bool = False) -> None:
        if self.set_profile_error:
            raise PermissionDeniedError(self.set_profile_error)
        details = parse_profile_xml(xml)
        if not details.name:
            raise BackendError("Profile XML has no name.")
        if details.name in self._profiles and not overwrite:
            raise BackendError(f"Profile '{details.name}' already exists.")
        self._profiles[details.name] = details.key or None
        self._temp_profiles[details.name] = details.key
        self._profile_ssids[details.name] = details.ssid
        self.set_profile_calls.append(details.name)

    def delete_profile(self, interface_guid: str, profile_name: str) -> None:
        self._profiles.pop(profile_name, None)
        self._profile_ssids.pop(profile_name, None)
        self._temp_profiles.pop(profile_name, None)
        self.delete_profile_calls.append(profile_name)

    def connect(
        self, interface_guid: str, ssid: str, profile_name: str, bssid: str = ""
    ) -> None:
        self.connect_calls.append((ssid, profile_name))
        if self.connect_error:
            raise BackendError(self.connect_error)
        if self.connect_behavior == "raise":
            raise PermissionDeniedError("connect denied")
        if self.connect_behavior == "timeout":
            return
        if self.connect_behavior == "fail":
            raise BackendError("authentication failed")
        candidate = self._temp_profiles.get(profile_name) or self._profiles.get(profile_name)
        allowed = self.expected_keys.get(ssid)
        if allowed is not None and candidate not in allowed:
            raise BackendError("The key is incorrect.")
        self.set_connected(ssid, bssid)

    def disconnect(self, interface_guid: str) -> None:
        self.disconnect_calls += 1
        self.set_disconnected()

    def close(self) -> None:
        self.closed = True
