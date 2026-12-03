"""ctypes binding for the Windows Native WLAN API (wlanapi.dll).

Only this module knows about C structures. Everything above it consumes
:class:`core.models` objects, which keeps the rest of the app testable.

Structures follow the Windows SDK definitions (wlanapi.h / dot11types.h).
"""

from __future__ import annotations

import ctypes
import time
import uuid
from ctypes import wintypes
from dataclasses import dataclass

from core.backend import (
    BackendError,
    NoKeyAvailableError,
    PermissionDeniedError,
    ProfileNotFoundError,
    WlanUnavailableError,
)
from core.models import (
    AdapterInfo,
    CurrentConnection,
    SavedProfile,
    WifiNetwork,
    band_from_frequency,
    frequency_to_channel,
    security_from_algorithms,
    security_from_text,
)
from core.profile_xml import parse_profile_xml
from utils.windows_permissions import require_windows

# ---------------------------------------------------------------- constants
WLAN_CLIENT_VERSION = 2
WCHAR_COUNT = 256
DOT11_BSS_TYPE_INFRASTRUCTURE = 1
DOT11_BSS_TYPE_ANY = 3
WLAN_CONNECTION_MODE_PROFILE = 0
WLAN_PROFILE_GET_PLAINTEXT_KEY = 0x00000004
WLAN_AVAILABLE_NETWORK_INCLUDE_ALL_MANUAL_PROFILES = 0x00000003
WLAN_INTF_OPCODE_CURRENT_CONNECTION = 7
WLAN_SCAN_SETTLE_SECONDS = 2.0
ERROR_SUCCESS = 0

_ERROR_MESSAGES = {
    5: "Windows denied access (try running as administrator for this profile).",
    8: "Not enough memory to complete the WLAN request.",
    13: "The data is invalid.",
    31: "The WLAN service is not available.",
    50: "The request is not supported by this adapter.",
    87: "The WLAN request was invalid.",
    1062: "The WLAN AutoConfig service is not running.",
    1168: "The element was not found.",
    1203: "No network adapter is available.",
    5023: "The WLAN interface is in an invalid state.",
}

_ADAPTER_STATES = {
    0: "not ready",
    1: "connected",
    2: "ad-hoc network formed",
    3: "disconnected",
    4: "disconnecting",
    5: "associating",
    6: "discovering",
    7: "authenticating",
}

_AUTH_LABELS = {
    1: "Open",
    2: "WEP",
    3: "WPA-Enterprise",
    4: "WPA-Personal",
    5: "WPA-None",
    6: "WPA2-Enterprise",
    7: "WPA2-Personal",
    8: "WPA3-Enterprise 192-bit",
    9: "WPA3-Personal",
    10: "OWE",
    11: "WPA3-Enterprise",
}

_CIPHER_LABELS = {
    0: "None",
    1: "WEP40",
    2: "TKIP",
    3: "WRAP",
    4: "CCMP",
    5: "WEP104",
    6: "BIP",
    8: "GCMP",
    9: "GCMP-256",
    10: "CCMP-256",
    11: "BIP-GMAC-128",
    12: "BIP-GMAC-256",
    13: "BIP-CMAC-256",
}

_PHY_LABELS = {
    1: "FHSS",
    2: "DSSS",
    3: "IR",
    4: "OFDM",
    5: "HR-DSSS",
    6: "ERP",
    7: "802.11n",
    8: "802.11ac",
    9: "802.11ad",
    10: "802.11ax",
    11: "802.11be",
}


# ---------------------------------------------------------------- structures
class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __str__(self) -> str:
        return str(uuid.UUID(bytes_le=bytes(self)))


class DOT11_SSID(ctypes.Structure):
    _fields_ = [("uSSIDLength", wintypes.ULONG), ("ucSSID", ctypes.c_ubyte * 32)]

    def text(self) -> str:
        length = min(int(self.uSSIDLength), 32)
        return bytes(self.ucSSID[:length]).decode("utf-8", errors="replace")

    def bytes_value(self) -> bytes:
        length = min(int(self.uSSIDLength), 32)
        return bytes(self.ucSSID[:length])


DOT11_MAC_ADDRESS = ctypes.c_ubyte * 6


class WLAN_INTERFACE_INFO(ctypes.Structure):
    _fields_ = [
        ("InterfaceGuid", GUID),
        ("strInterfaceDescription", wintypes.WCHAR * WCHAR_COUNT),
        ("isState", wintypes.DWORD),
    ]


class WLAN_INTERFACE_INFO_LIST(ctypes.Structure):
    _fields_ = [
        ("dwNumberOfItems", wintypes.DWORD),
        ("dwIndex", wintypes.DWORD),
        ("InterfaceInfo", WLAN_INTERFACE_INFO * 1),
    ]


class WLAN_AVAILABLE_NETWORK(ctypes.Structure):
    _fields_ = [
        ("strProfileName", wintypes.WCHAR * WCHAR_COUNT),
        ("dot11Ssid", DOT11_SSID),
        ("dot11BssType", wintypes.DWORD),
        ("uNumberOfBssids", wintypes.ULONG),
        ("bNetworkConnectable", wintypes.BOOL),
        ("wlanNotConnectableReason", wintypes.DWORD),
        ("uNumberOfPhyTypes", wintypes.ULONG),
        ("dot11PhyTypes", wintypes.DWORD * 8),
        ("bMorePhyTypes", wintypes.BOOL),
        ("wlanSignalQuality", wintypes.ULONG),
        ("bSecurityEnabled", wintypes.BOOL),
        ("dot11DefaultAuthAlgorithm", wintypes.DWORD),
        ("dot11DefaultCipherAlgorithm", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("dwReserved", wintypes.DWORD),
    ]


class WLAN_AVAILABLE_NETWORK_LIST(ctypes.Structure):
    _fields_ = [
        ("dwNumberOfItems", wintypes.DWORD),
        ("dwIndex", wintypes.DWORD),
        ("Network", WLAN_AVAILABLE_NETWORK * 1),
    ]


class WLAN_RATE_SET(ctypes.Structure):
    _fields_ = [("uRateSetLength", wintypes.ULONG), ("usRateSet", wintypes.USHORT * 126)]


class WLAN_BSS_ENTRY(ctypes.Structure):
    _fields_ = [
        ("dot11Ssid", DOT11_SSID),
        ("uPhyId", wintypes.ULONG),
        ("dot11Bssid", DOT11_MAC_ADDRESS),
        ("dot11BssType", wintypes.DWORD),
        ("dot11BssPhyType", wintypes.DWORD),
        ("lRssi", wintypes.LONG),
        ("uLinkQuality", wintypes.ULONG),
        ("bInRegDomain", wintypes.BOOLEAN),
        ("usBeaconPeriod", wintypes.USHORT),
        ("ullTimestamp", ctypes.c_ulonglong),
        ("ullHostTimestamp", ctypes.c_ulonglong),
        ("usCapabilityInformation", wintypes.USHORT),
        ("ulChCenterFrequency", wintypes.ULONG),
        ("wlanRateSet", WLAN_RATE_SET),
        ("ulIeOffset", wintypes.ULONG),
        ("ulIeSize", wintypes.ULONG),
    ]


class WLAN_BSS_LIST(ctypes.Structure):
    _fields_ = [
        ("dwTotalSize", wintypes.DWORD),
        ("dwNumberOfItems", wintypes.DWORD),
        ("wlanBssEntries", WLAN_BSS_ENTRY * 1),
    ]


class WLAN_PROFILE_INFO(ctypes.Structure):
    _fields_ = [
        ("strProfileName", wintypes.WCHAR * WCHAR_COUNT),
        ("dwFlags", wintypes.DWORD),
    ]


class WLAN_PROFILE_INFO_LIST(ctypes.Structure):
    _fields_ = [
        ("dwNumberOfItems", wintypes.DWORD),
        ("dwIndex", wintypes.DWORD),
        ("ProfileInfo", WLAN_PROFILE_INFO * 1),
    ]


class WLAN_ASSOCIATION_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("dot11Ssid", DOT11_SSID),
        ("dot11BssType", wintypes.DWORD),
        ("dot11Bssid", DOT11_MAC_ADDRESS),
        ("dot11PhyType", wintypes.DWORD),
        ("uDot11PhyIndex", wintypes.ULONG),
        ("wlanSignalQuality", wintypes.ULONG),
        ("ulRxRate", wintypes.ULONG),
        ("ulTxRate", wintypes.ULONG),
    ]


class WLAN_SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("bSecurityEnabled", wintypes.BOOL),
        ("bOneXEnabled", wintypes.BOOL),
        ("dot11AuthAlgorithm", wintypes.DWORD),
        ("dot11CipherAlgorithm", wintypes.DWORD),
    ]


class WLAN_CONNECTION_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("isState", wintypes.DWORD),
        ("wlanConnectionMode", wintypes.DWORD),
        ("strProfileName", wintypes.WCHAR * WCHAR_COUNT),
        ("wlanAssociationAttributes", WLAN_ASSOCIATION_ATTRIBUTES),
        ("wlanSecurityAttributes", WLAN_SECURITY_ATTRIBUTES),
    ]


class WLAN_CONNECTION_PARAMETERS(ctypes.Structure):
    _fields_ = [
        ("wlanConnectionMode", wintypes.DWORD),
        ("strProfile", wintypes.LPCWSTR),
        ("pDot11Ssid", ctypes.POINTER(DOT11_SSID)),
        ("pDesiredBssType", ctypes.POINTER(wintypes.DWORD)),
        ("pDot11BssType", ctypes.POINTER(wintypes.DWORD)),
        ("dwFlags", wintypes.DWORD),
    ]


# ---------------------------------------------------------------- function table
def _load_wlanapi():
    require_windows()
    try:
        return ctypes.WinDLL("wlanapi.dll")
    except OSError as exc:  # pragma: no cover - only on exotic Windows installs
        raise WlanUnavailableError(f"wlanapi.dll could not be loaded: {exc}") from exc


def _define(api, name, restype, argtypes):
    function = getattr(api, name)
    function.restype = restype
    function.argtypes = argtypes
    return function


_api = None
_functions: dict[str, object] = {}


def _fn(name: str):
    global _api
    if not _functions:
        _api = _load_wlanapi()
        _define(_api, "WlanOpenHandle", wintypes.DWORD,
                [wintypes.DWORD, wintypes.LPVOID, ctypes.POINTER(wintypes.DWORD),
                 ctypes.POINTER(wintypes.HANDLE)])
        _define(_api, "WlanCloseHandle", wintypes.DWORD,
                [wintypes.HANDLE, wintypes.LPVOID])
        _define(_api, "WlanFreeMemory", None, [ctypes.c_void_p])
        _define(_api, "WlanEnumInterfaces", wintypes.DWORD,
                [wintypes.HANDLE, wintypes.LPVOID,
                 ctypes.POINTER(ctypes.POINTER(WLAN_INTERFACE_INFO_LIST))])
        _define(_api, "WlanGetAvailableNetworkList", wintypes.DWORD,
                [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.DWORD, wintypes.LPVOID,
                 ctypes.POINTER(ctypes.POINTER(WLAN_AVAILABLE_NETWORK_LIST))])
        _define(_api, "WlanGetNetworkBssList", wintypes.DWORD,
                [wintypes.HANDLE, ctypes.POINTER(GUID), ctypes.POINTER(DOT11_SSID),
                 wintypes.DWORD, wintypes.BOOL, wintypes.LPVOID,
                 ctypes.POINTER(ctypes.POINTER(WLAN_BSS_LIST))])
        _define(_api, "WlanQueryInterface", wintypes.DWORD,
                [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.DWORD, wintypes.LPVOID,
                 ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(ctypes.c_void_p),
                 ctypes.POINTER(wintypes.DWORD)])
        _define(_api, "WlanGetProfileList", wintypes.DWORD,
                [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.LPVOID,
                 ctypes.POINTER(ctypes.POINTER(WLAN_PROFILE_INFO_LIST))])
        _define(_api, "WlanGetProfile", wintypes.DWORD,
                [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.LPCWSTR, wintypes.LPVOID,
                 ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(wintypes.DWORD),
                 ctypes.POINTER(wintypes.DWORD)])
        _define(_api, "WlanSetProfile", wintypes.DWORD,
                [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.DWORD, wintypes.LPCWSTR,
                 wintypes.LPCWSTR, wintypes.BOOL, wintypes.LPVOID,
                 ctypes.POINTER(wintypes.DWORD)])
        _define(_api, "WlanDeleteProfile", wintypes.DWORD,
                [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.LPCWSTR, wintypes.LPVOID])
        _define(_api, "WlanConnect", wintypes.DWORD,
                [wintypes.HANDLE, ctypes.POINTER(GUID),
                 ctypes.POINTER(WLAN_CONNECTION_PARAMETERS), wintypes.LPVOID])
        _define(_api, "WlanDisconnect", wintypes.DWORD,
                [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.LPVOID])
        _define(_api, "WlanScan", wintypes.DWORD,
                [wintypes.HANDLE, ctypes.POINTER(GUID), ctypes.POINTER(DOT11_SSID),
                 wintypes.LPVOID, wintypes.LPVOID])
        _functions.update(
            {name: getattr(_api, name) for name in (
                "WlanOpenHandle", "WlanCloseHandle", "WlanFreeMemory", "WlanEnumInterfaces",
                "WlanGetAvailableNetworkList", "WlanGetNetworkBssList", "WlanQueryInterface",
                "WlanGetProfileList", "WlanGetProfile", "WlanSetProfile", "WlanDeleteProfile",
                "WlanConnect", "WlanDisconnect", "WlanScan",
            )}
        )
    return _functions[name]


def _guid_from_string(value: str) -> GUID:
    parsed = uuid.UUID(value.strip("{}"))
    return GUID.from_buffer_copy(parsed.bytes_le)


def _format_mac(address) -> str:
    return ":".join(f"{octet:02X}" for octet in bytes(address))


def _check(code: int, context: str = "") -> None:
    if code == ERROR_SUCCESS:
        return
    message = _ERROR_MESSAGES.get(code, f"WLAN API error {code}.")
    detail = f"{context}: {message}" if context else message
    if code in (5,):
        raise PermissionDeniedError(detail)
    if code in (1168,):
        raise ProfileNotFoundError(detail)
    raise BackendError(detail)


class WlanApiBackend:
    name = "wlanapi"

    def __init__(self) -> None:
        self._handle = wintypes.HANDLE()
        negotiated = wintypes.DWORD()
        open_handle = _fn("WlanOpenHandle")
        code = open_handle(
            WLAN_CLIENT_VERSION, None, ctypes.byref(negotiated), ctypes.byref(self._handle)
        )
        if code != ERROR_SUCCESS:
            raise WlanUnavailableError(
                _ERROR_MESSAGES.get(code, f"Could not open the Windows WLAN service ({code}).")
            )
        self._closed = False

    # ------------------------------------------------------------------ adapters
    def list_interfaces(self) -> list[AdapterInfo]:
        self._ensure_open()
        pointer = ctypes.POINTER(WLAN_INTERFACE_INFO_LIST)()
        _check(_fn("WlanEnumInterfaces")(self._handle, None, ctypes.byref(pointer)), "enumerate")
        try:
            items = _array_from_list(pointer, WLAN_INTERFACE_INFO_LIST, "InterfaceInfo")
            adapters = []
            for item in items:
                adapters.append(
                    AdapterInfo(
                        guid=str(item.InterfaceGuid),
                        name=item.strInterfaceDescription,
                        description=item.strInterfaceDescription,
                        state=_ADAPTER_STATES.get(int(item.isState), "unknown"),
                        is_connected=int(item.isState) == 1,
                        backend=self.name,
                    )
                )
            return adapters
        finally:
            _free(pointer)

    # ------------------------------------------------------------------ scanning
    def scan_networks(self, interface_guid: str) -> list[WifiNetwork]:
        self._ensure_open()
        guid = _guid_from_string(interface_guid)
        # Ask the driver for a fresh scan; failures are non-fatal (busy drivers).
        try:
            _fn("WlanScan")(self._handle, ctypes.byref(guid), None, None, None)
            time.sleep(WLAN_SCAN_SETTLE_SECONDS)
        except Exception:
            pass
        available = self._available_networks(guid)
        bss_entries = self._bss_entries(guid)
        current = self.current_connection(interface_guid)
        return _merge_scan(available, bss_entries, current)

    def _available_networks(self, guid: GUID) -> list[_AvailableNetwork]:
        pointer = ctypes.POINTER(WLAN_AVAILABLE_NETWORK_LIST)()
        flags = WLAN_AVAILABLE_NETWORK_INCLUDE_ALL_MANUAL_PROFILES
        _check(
            _fn("WlanGetAvailableNetworkList")(
                self._handle, ctypes.byref(guid), flags, None, ctypes.byref(pointer)
            ),
            "scan",
        )
        try:
            snapshots = []
            for item in _array_from_list(pointer, WLAN_AVAILABLE_NETWORK_LIST, "Network"):
                snapshots.append(
                    _AvailableNetwork(
                        ssid_bytes=item.dot11Ssid.bytes_value(),
                        ssid=item.dot11Ssid.text(),
                        signal=int(item.wlanSignalQuality),
                        auth=int(item.dot11DefaultAuthAlgorithm),
                        cipher=int(item.dot11DefaultCipherAlgorithm),
                        profile=item.strProfileName,
                    )
                )
            return snapshots
        finally:
            _free(pointer)

    def _bss_entries(self, guid: GUID) -> list[_BssEntry]:
        pointer = ctypes.POINTER(WLAN_BSS_LIST)()
        code = _fn("WlanGetNetworkBssList")(
            self._handle,
            ctypes.byref(guid),
            None,
            DOT11_BSS_TYPE_ANY,
            False,
            None,
            ctypes.byref(pointer),
        )
        if code != ERROR_SUCCESS:
            # BSS details are optional; the SSID list is still usable.
            return []
        try:
            return _snapshot_bss_entries(pointer)
        finally:
            _free(pointer)

    # ------------------------------------------------------------------ current
    def current_connection(self, interface_guid: str) -> CurrentConnection | None:
        self._ensure_open()
        guid = _guid_from_string(interface_guid)
        data = ctypes.c_void_p()
        size = wintypes.DWORD()
        opcode_type = wintypes.DWORD()
        code = _fn("WlanQueryInterface")(
            self._handle,
            ctypes.byref(guid),
            WLAN_INTF_OPCODE_CURRENT_CONNECTION,
            None,
            ctypes.byref(size),
            ctypes.byref(data),
            ctypes.byref(opcode_type),
        )
        if code != ERROR_SUCCESS or not data:
            return None
        try:
            attributes = ctypes.cast(
                data, ctypes.POINTER(WLAN_CONNECTION_ATTRIBUTES)
            ).contents
            if int(attributes.isState) != 1:
                return None
            association = attributes.wlanAssociationAttributes
            security = attributes.wlanSecurityAttributes
            auth_value = int(security.dot11AuthAlgorithm)
            cipher_value = int(security.dot11CipherAlgorithm)
            return CurrentConnection(
                ssid=association.dot11Ssid.text(),
                bssid=_format_mac(association.dot11Bssid),
                signal_percent=int(association.wlanSignalQuality),
                profile_name=attributes.strProfileName,
                authentication=_AUTH_LABELS.get(auth_value, "Unknown"),
                encryption=_CIPHER_LABELS.get(cipher_value, "Unknown"),
                security=security_from_algorithms(auth_value, cipher_value),
            )
        finally:
            _free(data)

    # ------------------------------------------------------------------ profiles
    def list_profiles(self, interface_guid: str) -> list[SavedProfile]:
        self._ensure_open()
        guid = _guid_from_string(interface_guid)
        pointer = ctypes.POINTER(WLAN_PROFILE_INFO_LIST)()
        _check(
            _fn("WlanGetProfileList")(self._handle, ctypes.byref(guid), None, ctypes.byref(pointer)),
            "list profiles",
        )
        names: list[str] = []
        try:
            for item in _array_from_list(pointer, WLAN_PROFILE_INFO_LIST, "ProfileInfo"):
                names.append(item.strProfileName)
        finally:
            _free(pointer)

        current = self.current_connection(interface_guid)
        rows = []
        for name in names:
            authentication = ""
            encryption = ""
            security = security_from_text("")
            has_password: bool | None = None
            try:
                details = parse_profile_xml(self.get_profile_xml(interface_guid, name))
                authentication = _human_auth(details.authentication)
                encryption = details.encryption or ""
                security = security_from_text(authentication)
                has_password = details.has_key
            except BackendError:
                has_password = None
            rows.append(
                SavedProfile(
                    name=name,
                    authentication=authentication,
                    encryption=encryption,
                    security=security,
                    has_password=has_password,
                    is_connected=bool(current and current.ssid == name),
                )
            )
        return sorted(rows, key=lambda row: row.name.lower())

    def get_profile_xml(
        self, interface_guid: str, profile_name: str, *, plaintext: bool = False
    ) -> str:
        self._ensure_open()
        guid = _guid_from_string(interface_guid)
        xml_pointer = wintypes.LPWSTR()
        flags = wintypes.DWORD(WLAN_PROFILE_GET_PLAINTEXT_KEY if plaintext else 0)
        granted = wintypes.DWORD()
        code = _fn("WlanGetProfile")(
            self._handle,
            ctypes.byref(guid),
            profile_name,
            None,
            ctypes.byref(xml_pointer),
            ctypes.byref(flags),
            ctypes.byref(granted),
        )
        _check(code, f"read profile '{profile_name}'")
        try:
            return xml_pointer.value or ""
        finally:
            if xml_pointer:
                _free(xml_pointer)

    def get_profile_key(self, interface_guid: str, profile_name: str) -> str | None:
        details = parse_profile_xml(
            self.get_profile_xml(interface_guid, profile_name, plaintext=True)
        )
        if not details.key:
            raise NoKeyAvailableError(
                "This profile has no recoverable key (open network or externally managed)."
            )
        return details.key

    def set_profile(self, interface_guid: str, xml: str, *, overwrite: bool = False) -> None:
        self._ensure_open()
        guid = _guid_from_string(interface_guid)
        reason = wintypes.DWORD()
        code = _fn("WlanSetProfile")(
            self._handle,
            ctypes.byref(guid),
            0,
            xml,
            None,
            bool(overwrite),
            None,
            ctypes.byref(reason),
        )
        if code != ERROR_SUCCESS:
            raise BackendError(
                _ERROR_MESSAGES.get(code, f"Could not save the temporary profile (error {code}).")
            )

    def delete_profile(self, interface_guid: str, profile_name: str) -> None:
        self._ensure_open()
        guid = _guid_from_string(interface_guid)
        code = _fn("WlanDeleteProfile")(self._handle, ctypes.byref(guid), profile_name, None)
        if code != ERROR_SUCCESS and code != 1168:
            _check(code, "delete profile")

    def connect(
        self, interface_guid: str, ssid: str, profile_name: str, bssid: str = ""
    ) -> None:
        self._ensure_open()
        guid = _guid_from_string(interface_guid)
        ssid_struct = DOT11_SSID()
        encoded = ssid.encode("utf-8")[:32]
        ssid_struct.uSSIDLength = len(encoded)
        for index, value in enumerate(encoded):
            ssid_struct.ucSSID[index] = value
        bss_type = wintypes.DWORD(DOT11_BSS_TYPE_INFRASTRUCTURE)
        parameters = WLAN_CONNECTION_PARAMETERS(
            wlanConnectionMode=WLAN_CONNECTION_MODE_PROFILE,
            strProfile=profile_name,
            pDot11Ssid=ctypes.pointer(ssid_struct),
            pDesiredBssType=ctypes.pointer(bss_type),
            pDot11BssType=None,
            dwFlags=0,
        )
        code = _fn("WlanConnect")(
            self._handle, ctypes.byref(guid), ctypes.byref(parameters), None
        )
        _check(code, f"connect to '{ssid}'")

    def disconnect(self, interface_guid: str) -> None:
        self._ensure_open()
        guid = _guid_from_string(interface_guid)
        code = _fn("WlanDisconnect")(self._handle, ctypes.byref(guid), None)
        if code != ERROR_SUCCESS:
            _check(code, "disconnect")

    def close(self) -> None:
        if getattr(self, "_closed", True):
            return
        self._closed = True
        try:
            _fn("WlanCloseHandle")(self._handle, None)
        except Exception:
            pass

    # ------------------------------------------------------------------ helpers
    def _ensure_open(self) -> None:
        if getattr(self, "_closed", False):
            raise WlanUnavailableError("The WLAN backend has already been closed.")


# ---------------------------------------------------------------- helpers
def _array_from_list(pointer, list_type, field_name: str):
    count = int(pointer.contents.dwNumberOfItems)
    if count <= 0:
        return []
    offset = getattr(list_type, field_name).offset
    base = ctypes.addressof(pointer.contents) + offset
    array_field = next(field[1] for field in list_type._fields_ if field[0] == field_name)
    element_type = array_field._type_
    return (element_type * count).from_address(base)


def _free(pointer) -> None:
    try:
        _fn("WlanFreeMemory")(ctypes.cast(pointer, ctypes.c_void_p))
    except Exception:
        pass


def _human_auth(xml_auth: str) -> str:
    value = (xml_auth or "").strip()
    mapping = {
        "open": "Open",
        "shared": "WEP",
        "wep": "WEP",
        "wpa": "WPA-Enterprise",
        "wpapsk": "WPA-Personal",
        "wpa2": "WPA2-Enterprise",
        "wpa2psk": "WPA2-Personal",
        "wpa3": "WPA3-Personal",
        "wpa3sae": "WPA3-Personal",
        "owe": "OWE",
    }
    return mapping.get(value.lower(), value or "Unknown")


@dataclass(frozen=True)
class _AvailableNetwork:
    ssid_bytes: bytes
    ssid: str
    signal: int
    auth: int
    cipher: int
    profile: str


@dataclass(frozen=True)
class _BssEntry:
    ssid_bytes: bytes
    ssid: str
    bssid: str
    signal: int
    rssi: int
    frequency_mhz: int | None
    phy: str


def _snapshot_bss_entries(pointer) -> list[_BssEntry]:
    """Copy BSS entries into plain Python objects before the OS buffer is freed.

    The fixed-size ``WLAN_BSS_ENTRY`` records are contiguous; variable-length IE
    blobs follow the array, so only the fixed struct is read here.
    """
    count = int(pointer.contents.dwNumberOfItems)
    total = int(pointer.contents.dwTotalSize)
    base_address = ctypes.addressof(pointer.contents)
    address = base_address + WLAN_BSS_LIST.wlanBssEntries.offset
    end = base_address + total
    stride = ctypes.sizeof(WLAN_BSS_ENTRY)
    result: list[_BssEntry] = []
    for _ in range(count):
        if address + stride > end:
            break
        entry = WLAN_BSS_ENTRY.from_address(address)
        ssid_length = min(int(entry.dot11Ssid.uSSIDLength), 32)
        ssid_bytes = bytes(entry.dot11Ssid.ucSSID[:ssid_length])
        frequency_khz = int(entry.ulChCenterFrequency)
        result.append(
            _BssEntry(
                ssid_bytes=ssid_bytes,
                ssid=ssid_bytes.decode("utf-8", errors="replace"),
                bssid=_format_mac(entry.dot11Bssid),
                signal=int(entry.uLinkQuality),
                rssi=int(entry.lRssi),
                frequency_mhz=(frequency_khz // 1000) if frequency_khz else None,
                phy=_PHY_LABELS.get(int(entry.dot11BssPhyType), ""),
            )
        )
        address += stride
    return result


def _merge_scan(
    available: list[_AvailableNetwork],
    bss_entries: list[_BssEntry],
    current: CurrentConnection | None,
) -> list[WifiNetwork]:
    """Join SSID-level security data with BSSID-level radio data."""
    by_ssid: dict[bytes, list[_BssEntry]] = {}
    for entry in bss_entries:
        by_ssid.setdefault(entry.ssid_bytes, []).append(entry)

    rows: list[WifiNetwork] = []
    seen_bssids: set[str] = set()

    for network in available:
        auth_value = network.auth
        cipher_value = network.cipher
        security = security_from_algorithms(auth_value, cipher_value)
        auth_label = _AUTH_LABELS.get(auth_value, "Unknown")
        cipher_label = _CIPHER_LABELS.get(cipher_value, "Unknown")
        matches = by_ssid.get(network.ssid_bytes, [])
        if not matches:
            rows.append(
                _build_network(
                    ssid=network.ssid,
                    bssid="",
                    signal=network.signal,
                    rssi=None,
                    auth_label=auth_label,
                    cipher_label=cipher_label,
                    security=security,
                    frequency=None,
                    phy="",
                    profile=network.profile,
                    connected=bool(current and current.ssid == network.ssid and not current.bssid),
                )
            )
            continue
        for entry in matches:
            if entry.bssid in seen_bssids:
                continue
            seen_bssids.add(entry.bssid)
            rows.append(
                _build_network(
                    ssid=network.ssid,
                    bssid=entry.bssid,
                    signal=entry.signal,
                    rssi=entry.rssi,
                    auth_label=auth_label,
                    cipher_label=cipher_label,
                    security=security,
                    frequency=entry.frequency_mhz,
                    phy=entry.phy,
                    profile=network.profile,
                    connected=_is_connected(current, network.ssid, entry.bssid),
                )
            )

    # Hidden SSIDs frequently appear only in the BSS list.
    for ssid_bytes, entries in by_ssid.items():
        for entry in entries:
            if entry.bssid in seen_bssids:
                continue
            seen_bssids.add(entry.bssid)
            ssid = ssid_bytes.decode("utf-8", errors="replace")
            current_security = current.security if current else security_from_algorithms(0, 0)
            rows.append(
                _build_network(
                    ssid=ssid,
                    bssid=entry.bssid,
                    signal=entry.signal,
                    rssi=entry.rssi,
                    auth_label=current.authentication if current else "Unknown",
                    cipher_label=current.encryption if current else "Unknown",
                    security=current_security,
                    frequency=entry.frequency_mhz,
                    phy=entry.phy,
                    profile="",
                    connected=_is_connected(current, ssid, entry.bssid),
                )
            )
    return rows


def _is_connected(current: CurrentConnection | None, ssid: str, bssid: str) -> bool:
    if not current:
        return False
    if current.ssid != ssid:
        return False
    return not current.bssid or not bssid or current.bssid.upper() == bssid.upper()


def _build_network(
    *,
    ssid: str,
    bssid: str,
    signal: int,
    rssi: int | None,
    auth_label: str,
    cipher_label: str,
    security,
    frequency: int | None,
    phy: str,
    profile: str,
    connected: bool,
) -> WifiNetwork:
    frequency_value = frequency if frequency and frequency > 100 else None
    channel = frequency_to_channel(frequency_value)
    return WifiNetwork(
        ssid=ssid,
        bssid=bssid,
        signal_percent=max(0, min(100, signal)),
        rssi=rssi,
        authentication=auth_label,
        encryption=cipher_label,
        security=security,
        channel=channel,
        frequency_mhz=frequency_value,
        band=band_from_frequency(frequency_value),
        radio_type=phy,
        is_connected=connected,
        is_hidden=not ssid,
        profile_name=profile,
    )
