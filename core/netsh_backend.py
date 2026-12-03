"""Fallback backend built on the supported `netsh wlan` command set.

Only used when the native WLAN API is unavailable. Commands are always passed as
argument lists (never a shell string) and run without a console window.
"""

from __future__ import annotations

import locale
import re
import shutil
import subprocess

from core.backend import (
    BackendError,
    NoKeyAvailableError,
    PermissionDeniedError,
    ProfileNotFoundError,
    WlanUnavailableError,
)
from core.profile_xml import build_profile_xml
from core.models import (
    AdapterInfo,
    CurrentConnection,
    SavedProfile,
    WifiNetwork,
    band_from_frequency,
    channel_to_frequency,
    security_from_text,
)

_CREATE_NO_WINDOW = 0x08000000
_SSID_RE = re.compile(r"^\s*SSID\s+\d+\s*:\s*(.*)$", re.IGNORECASE)
_BSSID_RE = re.compile(r"^\s*BSSID\s+\d+\s*:\s*(.*)$", re.IGNORECASE)
_PROFILE_RE = re.compile(r"^\s*All User Profile\s*:\s*(.*)$", re.IGNORECASE)
_SIGNAL_RE = re.compile(r"(\d+)\s*%")

_XML_AUTH = {
    "open": "open",
    "wep": "shared",
    "wpa-personal": "WPAPSK",
    "wpa2-personal": "WPA2PSK",
    "wpa3-personal": "WPA3SAE",
    "wpa-enterprise": "WPA",
    "wpa2-enterprise": "WPA2",
    "wpa3-enterprise": "WPA3",
}


class NetshBackend:
    name = "netsh"

    def __init__(self) -> None:
        if not shutil.which("netsh"):
            raise WlanUnavailableError("netsh is not available on this system.")
        self._closed = False

    # ------------------------------------------------------------------ command
    def _run(self, *args: str, timeout: float = 20.0) -> str:
        if self._closed:
            raise WlanUnavailableError("The netsh backend has already been closed.")
        command = ["netsh", "wlan", *args]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                timeout=timeout,
                creationflags=_CREATE_NO_WINDOW,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise WlanUnavailableError(f"netsh failed to run: {exc}") from exc
        output = _decode(completed.stdout) or _decode(completed.stderr)
        if completed.returncode != 0:
            message = output.strip().splitlines()[-1] if output.strip() else "unknown error"
            lowered = message.lower()
            if "access is denied" in lowered or "requires elevation" in lowered:
                raise PermissionDeniedError(message)
            raise BackendError(message or f"netsh exited with {completed.returncode}.")
        return output

    # ------------------------------------------------------------------ adapters
    def list_interfaces(self) -> list[AdapterInfo]:
        text = self._run("show", "interfaces")
        blocks = _interface_blocks(text)
        adapters: list[AdapterInfo] = []
        for index, fields in enumerate(blocks):
            name = fields.get("name", f"Wi-Fi {index + 1}")
            state = fields.get("state", "unknown").lower()
            adapters.append(
                AdapterInfo(
                    guid=fields.get("guid", ""),
                    name=name,
                    description=fields.get("description", name),
                    state=state,
                    is_connected=state.startswith("connected"),
                    backend=self.name,
                )
            )
        return adapters

    def _primary_guid(self) -> str:
        adapters = self.list_interfaces()
        if not adapters:
            raise WlanUnavailableError("No wireless interface was found.")
        for adapter in adapters:
            if adapter.is_connected:
                return adapter.guid
        return adapters[0].guid

    # ------------------------------------------------------------------ scanning
    def scan_networks(self, interface_guid: str) -> list[WifiNetwork]:
        text = self._run("show", "networks", "mode=bssid")
        current = self.current_connection(interface_guid)
        rows: list[WifiNetwork] = []
        ssid = ""
        authentication = ""
        encryption = ""
        bssid = ""
        fields: dict[str, str] = {}

        def flush() -> None:
            nonlocal ssid, authentication, encryption, bssid, fields
            if not ssid and not bssid:
                fields = {}
                return
            signal_match = _SIGNAL_RE.search(fields.get("signal", ""))
            signal = int(signal_match.group(1)) if signal_match else 0
            channel = _to_int(fields.get("channel"))
            frequency = channel_to_frequency(channel)
            security = security_from_text(authentication)
            rows.append(
                WifiNetwork(
                    ssid=ssid,
                    bssid=bssid.upper(),
                    signal_percent=signal,
                    authentication=authentication or "Unknown",
                    encryption=encryption or "Unknown",
                    security=security,
                    channel=channel,
                    frequency_mhz=frequency,
                    band=band_from_frequency(frequency),
                    radio_type=fields.get("radio type", ""),
                    is_connected=bool(
                        current
                        and current.ssid == ssid
                        and (not current.bssid or not bssid or current.bssid == bssid.upper())
                    ),
                    is_hidden=not ssid,
                    bss_type=fields.get("network type", "Infrastructure"),
                )
            )
            bssid = ""
            fields = {}

        for line in text.splitlines():
            ssid_match = _SSID_RE.match(line)
            if ssid_match:
                flush()
                ssid = ssid_match.group(1).strip()
                authentication = ""
                encryption = ""
                continue
            bssid_match = _BSSID_RE.match(line)
            if bssid_match:
                if bssid:
                    flush()
                bssid = bssid_match.group(1).strip()
                continue
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key.strip().lower()] = value.strip()
                if key.strip().lower() == "authentication":
                    authentication = value.strip()
                elif key.strip().lower() == "encryption":
                    encryption = value.strip()
        flush()
        return _dedupe_rows(rows)

    # ------------------------------------------------------------------ current
    def current_connection(self, interface_guid: str) -> CurrentConnection | None:
        text = self._run("show", "interfaces")
        for fields in _interface_blocks(text):
            state = fields.get("state", "").lower()
            if not state.startswith("connected"):
                continue
            ssid = fields.get("ssid", "")
            if not ssid:
                continue
            authentication = fields.get("authentication", "")
            encryption = fields.get("cipher", "")
            signal_match = _SIGNAL_RE.search(fields.get("signal", ""))
            return CurrentConnection(
                ssid=ssid,
                bssid=(fields.get("bssid") or fields.get("ap bssid") or "").upper(),
                signal_percent=int(signal_match.group(1)) if signal_match else 0,
                profile_name=fields.get("profile", ssid),
                authentication=authentication,
                encryption=encryption,
                security=security_from_text(authentication),
            )
        return None

    # ------------------------------------------------------------------ profiles
    def list_profiles(self, interface_guid: str) -> list[SavedProfile]:
        text = self._run("show", "profiles")
        names: list[str] = []
        for line in text.splitlines():
            match = _PROFILE_RE.match(line)
            if match:
                names.append(match.group(1).strip())
            elif ":" in line and "profile" in line.lower():
                value = line.split(":", 1)[1].strip()
                if value and value not in names:
                    names.append(value)
        current = self.current_connection(interface_guid)
        rows = []
        for name in names:
            authentication = ""
            encryption = ""
            has_password: bool | None = None
            try:
                details = self._profile_details(name)
                authentication = details.get("authentication", "")
                encryption = details.get("cipher", "")
                key_state = details.get("security key", "").lower()
                has_password = key_state.startswith("present")
                if not has_password and security_from_text(authentication).is_psk:
                    has_password = None
            except BackendError:
                pass
            rows.append(
                SavedProfile(
                    name=name,
                    authentication=authentication,
                    encryption=encryption,
                    security=security_from_text(authentication),
                    has_password=has_password,
                    is_connected=bool(current and current.ssid == name),
                )
            )
        return sorted(rows, key=lambda row: row.name.lower())

    def _profile_details(self, name: str) -> dict[str, str]:
        text = self._run("show", "profile", f"name={name}")
        fields: dict[str, str] = {}
        for line in text.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key.strip().lower()] = value.strip()
        return fields

    def get_profile_xml(
        self, interface_guid: str, profile_name: str, *, plaintext: bool = False
    ) -> str:
        details = self._profile_details(profile_name)
        if not details:
            raise ProfileNotFoundError(profile_name)
        authentication = details.get("authentication", "")
        encryption = details.get("cipher", "")
        key = ""
        if plaintext:
            key = self.get_profile_key(interface_guid, profile_name) or ""
        return build_profile_xml(
            profile_name,
            key,
            profile_name=profile_name,
            authentication=_XML_AUTH.get(authentication.lower(), "WPA2PSK"),
            encryption="AES" if "ccmp" in encryption.lower() or "aes" in encryption.lower() else "TKIP",
        )

    def get_profile_key(self, interface_guid: str, profile_name: str) -> str | None:
        text = self._run("show", "profile", f"name={profile_name}", "key=clear")
        for line in text.splitlines():
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            if key.strip().lower() in ("key content", "key"):
                value = value.strip()
                if value:
                    return value
        raise NoKeyAvailableError(
            "This profile has no recoverable key (open network or externally managed)."
        )

    # ------------------------------------------------------------------ mutations
    def set_profile(self, interface_guid: str, xml: str, *, overwrite: bool = False) -> None:
        raise BackendError(
            "Live verification requires the native Windows WLAN API backend. "
            "Use offline auditing on this system."
        )

    def delete_profile(self, interface_guid: str, profile_name: str) -> None:
        self._run("delete", "profile", f"name={profile_name}")

    def connect(
        self, interface_guid: str, ssid: str, profile_name: str, bssid: str = ""
    ) -> None:
        self._run("connect", f"name={profile_name}", f"ssid={ssid}")

    def disconnect(self, interface_guid: str) -> None:
        self._run("disconnect")

    def close(self) -> None:
        self._closed = True


# ---------------------------------------------------------------- parsing helpers
def _decode(raw: bytes | None) -> str:
    if not raw:
        return ""
    for encoding in ("utf-8", "oem", locale.getpreferredencoding(False), "latin-1"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("latin-1", errors="replace")


def _interface_blocks(text: str) -> list[dict[str, str]]:
    blocks: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if not key or not value:
            continue
        if key == "name" and current:
            blocks.append(current)
            current = {}
        current[key] = value
    if current:
        blocks.append(current)
    return blocks


def _to_int(value: str | None) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _dedupe_rows(rows: list[WifiNetwork]) -> list[WifiNetwork]:
    seen: set[tuple[str, str]] = set()
    unique: list[WifiNetwork] = []
    for row in rows:
        key = (row.ssid, row.bssid)
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique
