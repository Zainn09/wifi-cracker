"""Domain model helpers (pure functions, no OS calls)."""

from __future__ import annotations

from core.models import (
    AuditReport,
    AuditStatus,
    Band,
    SecurityType,
    WifiNetwork,
    band_from_frequency,
    channel_to_frequency,
    frequency_to_channel,
    security_from_algorithms,
    security_from_text,
    signal_label,
)
from utils.security import Secret


def test_security_text_mapping():
    assert security_from_text("Open") is SecurityType.OPEN
    assert security_from_text("WPA2-Personal") is SecurityType.WPA2_PERSONAL
    assert security_from_text("WPA2-Enterprise") is SecurityType.ENTERPRISE
    assert security_from_text("WPA3-Personal") is SecurityType.WPA3_PERSONAL
    assert security_from_text("WEP") is SecurityType.WEP
    assert security_from_text("") is SecurityType.UNKNOWN


def test_security_algorithm_mapping():
    assert security_from_algorithms(1, 0) is SecurityType.OPEN
    assert security_from_algorithms(1, 1) is SecurityType.WEP
    assert security_from_algorithms(4, 2) is SecurityType.WPA_PERSONAL
    assert security_from_algorithms(7, 4) is SecurityType.WPA2_PERSONAL
    assert security_from_algorithms(9, 9) is SecurityType.WPA3_PERSONAL
    assert security_from_algorithms(6, 4) is SecurityType.ENTERPRISE
    assert security_from_algorithms(99, 0) is SecurityType.UNKNOWN


def test_bands_and_channels():
    assert band_from_frequency(2437) is Band.BAND_2_4
    assert band_from_frequency(5180) is Band.BAND_5
    assert band_from_frequency(6115) is Band.BAND_6
    assert band_from_frequency(None) is Band.UNKNOWN
    assert channel_to_frequency(1) == 2412
    assert channel_to_frequency(36) == 5180
    assert frequency_to_channel(2412) == 1
    assert frequency_to_channel(5180) == 36
    assert frequency_to_channel(None) is None


def test_network_display_and_matching():
    hidden = WifiNetwork(ssid="", bssid="AA:BB:CC:DD:EE:FF")
    assert hidden.display_ssid == "(hidden network)"
    assert hidden.key == "|AA:BB:CC:DD:EE:FF"
    network = WifiNetwork(ssid="Home", bssid="aa:bb:cc:dd:ee:ff")
    assert network.matches("Home")
    assert network.matches("Home", "AA:BB:CC:DD:EE:FF")
    assert not network.matches("Other")
    assert signal_label(85) == "Excellent"
    assert signal_label(0) == "Unknown"


def test_audit_report_masks_verified_password():
    report = AuditReport(
        target_ssid="Home",
        status=AuditStatus.VERIFIED,
        verified_password=Secret("hunter2"),
    )
    assert report.verified_password is not None
    assert "hunter2" not in str(report.verified_password)
    assert report.verified_password.reveal() == "hunter2"
