"""Domain models shared by services and views.

These objects are plain data: they never perform I/O and never log themselves.
Credentials are held in :class:`utils.security.Secret` so accidental display is masked.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from utils.security import Secret


class SecurityType(str, Enum):
    OPEN = "Open"
    WEP = "WEP"
    WPA_PERSONAL = "WPA-Personal"
    WPA2_PERSONAL = "WPA2-Personal"
    WPA3_PERSONAL = "WPA3-Personal"
    ENTERPRISE = "Enterprise"
    UNKNOWN = "Unknown"

    @property
    def is_psk(self) -> bool:
        return self in (
            SecurityType.WPA_PERSONAL,
            SecurityType.WPA2_PERSONAL,
            SecurityType.WPA3_PERSONAL,
        )

    @property
    def needs_password(self) -> bool:
        return self is not SecurityType.OPEN


class Band(str, Enum):
    BAND_2_4 = "2.4 GHz"
    BAND_5 = "5 GHz"
    BAND_6 = "6 GHz"
    UNKNOWN = "Unknown"


class RecoveryStatus(str, Enum):
    SUCCESS = "success"
    NO_KEY = "no_key"
    ACCESS_DENIED = "access_denied"
    NOT_FOUND = "not_found"
    UNSUPPORTED = "unsupported"
    ERROR = "error"


class AuditMode(str, Enum):
    OFFLINE = "offline"
    LIVE = "live"


class AuditStatus(str, Enum):
    COMPLETED = "completed"
    VERIFIED = "verified"
    NOT_VERIFIED = "not_verified"
    CANCELLED = "cancelled"
    FAILED = "failed"
    REFUSED = "refused"


@dataclass
class AdapterInfo:
    guid: str
    name: str
    description: str = ""
    state: str = "unknown"
    is_connected: bool = False
    backend: str = ""

    @property
    def display_name(self) -> str:
        return self.description or self.name or "Wi-Fi adapter"

    @property
    def state_label(self) -> str:
        return self.state.replace("_", " ").title()


@dataclass
class WifiNetwork:
    ssid: str = ""
    bssid: str = ""
    signal_percent: int = 0
    rssi: int | None = None
    authentication: str = ""
    encryption: str = ""
    security: SecurityType = SecurityType.UNKNOWN
    channel: int | None = None
    frequency_mhz: int | None = None
    band: Band = Band.UNKNOWN
    radio_type: str = ""
    is_connected: bool = False
    is_hidden: bool = False
    profile_name: str = ""
    bss_type: str = "Infrastructure"

    @property
    def display_ssid(self) -> str:
        return self.ssid if self.ssid else "(hidden network)"

    @property
    def security_label(self) -> str:
        return self.authentication or self.security.value

    @property
    def encryption_label(self) -> str:
        return self.encryption or "—"

    @property
    def supports_psk_audit(self) -> bool:
        return self.security.is_psk

    @property
    def key(self) -> str:
        return f"{self.ssid}|{self.bssid}"

    def matches(self, ssid: str, bssid: str = "") -> bool:
        if self.ssid != ssid:
            return False
        return not bssid or self.bssid.upper() == bssid.upper()


@dataclass
class CurrentConnection:
    ssid: str
    bssid: str = ""
    signal_percent: int = 0
    profile_name: str = ""
    authentication: str = ""
    encryption: str = ""
    security: SecurityType = SecurityType.UNKNOWN

    @property
    def display_ssid(self) -> str:
        return self.ssid or "(hidden network)"


@dataclass
class SavedProfile:
    name: str
    authentication: str = ""
    encryption: str = ""
    security: SecurityType = SecurityType.UNKNOWN
    has_password: bool | None = None
    is_connected: bool = False

    @property
    def security_label(self) -> str:
        return self.authentication or self.security.value


@dataclass
class RecoveryResult:
    profile_name: str
    status: RecoveryStatus
    password: Secret | None = None
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.status is RecoveryStatus.SUCCESS and self.password is not None


@dataclass
class ScanResult:
    networks: list[WifiNetwork] = field(default_factory=list)
    scanned_at: datetime | None = None
    adapter: AdapterInfo | None = None
    warnings: list[str] = field(default_factory=list)
    cached: bool = False

    @property
    def connected(self) -> WifiNetwork | None:
        return next((network for network in self.networks if network.is_connected), None)


@dataclass
class AuditReport:
    target_ssid: str
    target_bssid: str = ""
    audit_type: AuditMode = AuditMode.OFFLINE
    authorized: bool = False
    started_at: datetime | None = None
    ended_at: datetime | None = None
    candidates_analyzed: int = 0
    valid_candidates: int = 0
    weak_candidates: int = 0
    invalid_candidates: int = 0
    status: AuditStatus = AuditStatus.COMPLETED
    message: str = ""
    recommendations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    verified_password: Secret | None = None

    @property
    def duration_seconds(self) -> float:
        if not self.started_at or not self.ended_at:
            return 0.0
        return max(0.0, (self.ended_at - self.started_at).total_seconds())

    @property
    def duration_label(self) -> str:
        seconds = int(self.duration_seconds)
        if seconds < 60:
            return f"{seconds}s"
        return f"{seconds // 60}m {seconds % 60}s"

    @property
    def weak_ratio(self) -> float:
        if not self.valid_candidates:
            return 0.0
        return self.weak_candidates / self.valid_candidates


def band_from_frequency(frequency_mhz: int | None) -> Band:
    if not frequency_mhz:
        return Band.UNKNOWN
    if 2400 <= frequency_mhz < 2500:
        return Band.BAND_2_4
    if 4900 <= frequency_mhz < 5925:
        return Band.BAND_5
    if 5925 <= frequency_mhz <= 7125:
        return Band.BAND_6
    return Band.UNKNOWN


def channel_to_frequency(channel: int | None) -> int | None:
    """Best-effort mapping when only the channel is known (e.g. netsh)."""
    if not channel:
        return None
    if 1 <= channel <= 13:
        return 2407 + channel * 5
    if channel == 14:
        return 2484
    if 32 <= channel <= 177:
        return 5000 + channel * 5
    return None


def frequency_to_channel(frequency_mhz: int | None) -> int | None:
    if not frequency_mhz:
        return None
    if 2412 <= frequency_mhz <= 2472:
        return (frequency_mhz - 2407) // 5
    if frequency_mhz == 2484:
        return 14
    if 5000 < frequency_mhz < 5925:
        return (frequency_mhz - 5000) // 5
    if frequency_mhz >= 5955:
        return (frequency_mhz - 5950) // 5
    return None


def security_from_text(text: str) -> SecurityType:
    """Map netsh/XML auth strings to a coarse security type."""
    value = (text or "").strip().lower()
    if not value or value in ("unknown", "none"):
        return SecurityType.UNKNOWN
    if "open" in value:
        return SecurityType.OPEN
    if "wep" in value or "shared" in value:
        return SecurityType.WEP
    if "enterprise" in value or "802.1x" in value or value in ("wpa", "wpa2", "rsna"):
        if "psk" in value or "personal" in value:
            return SecurityType.WPA2_PERSONAL if "2" in value else SecurityType.WPA_PERSONAL
        return SecurityType.ENTERPRISE
    if "wpa3" in value or "sae" in value:
        return SecurityType.WPA3_PERSONAL
    if "wpa2" in value or "rsna" in value:
        return SecurityType.WPA2_PERSONAL
    if "wpa" in value:
        return SecurityType.WPA_PERSONAL
    return SecurityType.UNKNOWN


def security_from_algorithms(auth: int, cipher: int) -> SecurityType:
    """Map DOT11_AUTH_ALGORITHM / DOT11_CIPHER_ALGORITHM values from the WLAN API."""
    mapping = {
        1: SecurityType.OPEN,
        2: SecurityType.WEP,
        3: SecurityType.ENTERPRISE,  # WPA-Enterprise
        4: SecurityType.WPA_PERSONAL,
        5: SecurityType.WPA_PERSONAL,  # WPA-None (ad-hoc)
        6: SecurityType.ENTERPRISE,  # WPA2-Enterprise (RSNA)
        7: SecurityType.WPA2_PERSONAL,
        8: SecurityType.ENTERPRISE,  # WPA3-Enterprise 192-bit
        9: SecurityType.WPA3_PERSONAL,  # WPA3-SAE
        10: SecurityType.OPEN,  # OWE (enhanced open, no passphrase)
        11: SecurityType.ENTERPRISE,  # WPA3-Enterprise
    }
    if auth == 1 and cipher not in (0,):
        # Open authentication with WEP cipher is still WEP, not open.
        if cipher == 1:
            return SecurityType.WEP
    return mapping.get(auth, SecurityType.UNKNOWN)


def signal_label(percent: int) -> str:
    if percent >= 80:
        return "Excellent"
    if percent >= 60:
        return "Good"
    if percent >= 40:
        return "Fair"
    if percent > 0:
        return "Weak"
    return "Unknown"
