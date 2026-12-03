"""Backend contract fakes must behave like the real thing for tests."""

from __future__ import annotations

import pytest

from core.backend import (
    BackendError,
    FakeWlanBackend,
    NoKeyAvailableError,
    ProfileNotFoundError,
    WlanBackend,
)
from core.models import WifiNetwork
from core.profile_xml import build_profile_xml, parse_profile_xml


def test_profile_xml_roundtrip_with_special_characters():
    xml = build_profile_xml("Cafe & Bar", "p@ss<word>&", profile_name="Temp-1")
    details = parse_profile_xml(xml)
    assert details.name == "Temp-1"
    assert details.ssid == "Cafe & Bar"
    assert details.key == "p@ss<word>&"
    assert details.authentication == "WPA2PSK"
    assert details.has_key is True


def test_parse_bad_xml_is_graceful():
    empty = parse_profile_xml("not xml at all")
    assert empty.name == "" and empty.key == ""


def test_fake_backend_implements_protocol():
    assert isinstance(FakeWlanBackend(), WlanBackend)


def test_fake_scan_marks_connected_network():
    networks = [
        WifiNetwork(ssid="Home", bssid="AA:BB:CC:DD:EE:01", signal_percent=90),
        WifiNetwork(ssid="Guest", bssid="AA:BB:CC:DD:EE:02", signal_percent=40),
    ]
    fake = FakeWlanBackend(networks=networks)
    fake.set_connected("Home", "AA:BB:CC:DD:EE:01")
    rows = fake.scan_networks("{FAKE-GUID}")
    assert len(rows) == 2
    assert [row.is_connected for row in rows] == [True, False]


def test_fake_profile_key_and_errors():
    fake = FakeWlanBackend(profiles={"Home": "hunter2", "OpenNet": None})
    assert fake.get_profile_key("{FAKE-GUID}", "Home") == "hunter2"
    assert fake.get_profile_key("{FAKE-GUID}", "OpenNet") is None
    with pytest.raises(ProfileNotFoundError):
        fake.get_profile_key("{FAKE-GUID}", "Missing")


def test_fake_connect_respects_expected_key():
    fake = FakeWlanBackend(profiles={}, networks=[WifiNetwork(ssid="Home", bssid="AA:BB:CC:DD:EE:01")])
    fake.expected_keys = {"Home": {"correct-key"}}
    fake.set_profile(
        "{FAKE-GUID}", build_profile_xml("Home", "wrong-key", profile_name="Temp-A"), overwrite=True
    )
    with pytest.raises(BackendError):
        fake.connect("{FAKE-GUID}", "Home", "Temp-A")
    fake.set_profile(
        "{FAKE-GUID}", build_profile_xml("Home", "correct-key", profile_name="Temp-B"), overwrite=True
    )
    fake.connect("{FAKE-GUID}", "Home", "Temp-B")
    assert fake.current_connection("{FAKE-GUID}").ssid == "Home"
    assert len(fake.connect_calls) == 2
