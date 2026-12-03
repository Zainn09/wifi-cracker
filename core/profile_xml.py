"""WLAN profile XML parsing/building shared by the native and netsh backends."""

from __future__ import annotations

import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

from core.models import security_from_text

_NAMESPACE_RE = re.compile(r"\{[^}]+\}")


@dataclass(frozen=True)
class ProfileDetails:
    name: str = ""
    ssid: str = ""
    authentication: str = ""
    encryption: str = ""
    key: str = ""
    key_type: str = ""
    protected: bool = False
    use_onex: bool = False

    @property
    def has_key(self) -> bool:
        return bool(self.key)

    @property
    def security(self):
        return security_from_text(self.authentication)


def _local(tag: str) -> str:
    return _NAMESPACE_RE.sub("", tag)


def _text(root, name: str) -> str:
    for element in root.iter():
        if _local(element.tag) == name:
            text = "".join(element.itertext()).strip()
            if text:
                return text
    return ""


def parse_profile_xml(xml: str) -> ProfileDetails:
    """Parse the fields WiFi Explorer needs; tolerate namespaces and missing nodes."""
    if not xml or not xml.strip():
        return ProfileDetails()
    try:
        import xml.etree.ElementTree as ET

        root = ET.fromstring(xml)
    except ET.ParseError:
        return ProfileDetails()
    return ProfileDetails(
        name=_text(root, "name"),
        ssid=_text(root, "SSID") or _text(root, "name"),
        authentication=_text(root, "authentication"),
        encryption=_text(root, "encryption"),
        key=_text(root, "keyMaterial"),
        key_type=_text(root, "keyType"),
        protected=_text(root, "protected").lower() == "true",
        use_onex=_text(root, "useOneX").lower() == "true",
    )


def build_profile_xml(
    ssid: str,
    key: str,
    *,
    profile_name: str | None = None,
    authentication: str = "WPA2PSK",
    encryption: str = "AES",
) -> str:
    """Build a minimal per-user WPA-PSK profile. Caller validates ssid/key first."""
    name = escape(profile_name or ssid)
    ssid_safe = escape(ssid)
    key_safe = escape(key)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">\n'
        f"  <name>{name}</name>\n"
        "  <SSIDConfig>\n"
        f"    <SSID><name>{ssid_safe}</name></SSID>\n"
        "  </SSIDConfig>\n"
        "  <connectionType>ESS</connectionType>\n"
        "  <connectionMode>manual</connectionMode>\n"
        "  <MSM>\n"
        "    <security>\n"
        "      <authEncryption>\n"
        f"        <authentication>{escape(authentication)}</authentication>\n"
        f"        <encryption>{escape(encryption)}</encryption>\n"
        "        <useOneX>false</useOneX>\n"
        "      </authEncryption>\n"
        "      <sharedKey>\n"
        "        <keyType>passPhrase</keyType>\n"
        "        <protected>false</protected>\n"
        f"        <keyMaterial>{key_safe}</keyMaterial>\n"
        "      </sharedKey>\n"
        "    </security>\n"
        "  </MSM>\n"
        "</WLANProfile>\n"
    )
