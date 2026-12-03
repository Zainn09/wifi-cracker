"""Scan service tests use in-memory sources only."""

from __future__ import annotations

import pytest

from core.models import AdapterInfo, CurrentConnection, WifiNetwork
from core.wifi_scanner import ScanCancelled, ScanService, normalise_networks


class CountingSource:
    def __init__(self, networks, current=None, adapter=None):
        self.networks = networks
        self.current = current
        self.adapter = adapter
        self.scans = 0
        self.current_calls = 0

    def scan_networks(self):
        self.scans += 1
        return [WifiNetwork(**vars(network)) for network in self.networks]

    def current_connection(self):
        self.current_calls += 1
        return self.current


ADAPTER = AdapterInfo(guid="{TEST}", name="Wi-Fi", description="Test Adapter", state="connected")


def test_dedupe_merges_strongest_and_fills_missing_fields():
    weak = WifiNetwork(
        ssid="Home",
        bssid="aa:bb:cc:dd:ee:01",
        signal_percent=30,
        authentication="WPA2-Personal",
        channel=36,
        frequency_mhz=5180,
    )
    strong = WifiNetwork(ssid="Home", bssid="AA:BB:CC:DD:EE:01", signal_percent=85)
    rows = normalise_networks([weak, strong])
    assert len(rows) == 1
    merged = rows[0]
    assert merged.signal_percent == 85
    assert merged.authentication == "WPA2-Personal"
    assert merged.channel == 36
    assert merged.frequency_mhz == 5180
    assert merged.bssid == "AA:BB:CC:DD:EE:01"


def test_bssidless_row_is_dropped_when_concrete_bssid_exists():
    rows = normalise_networks(
        [
            WifiNetwork(ssid="Home", bssid="", signal_percent=70),
            WifiNetwork(ssid="Home", bssid="AA:BB:CC:DD:EE:01", signal_percent=60),
        ]
    )
    assert len(rows) == 1
    assert rows[0].bssid == "AA:BB:CC:DD:EE:01"


def test_hidden_network_kept_and_labelled():
    rows = normalise_networks(
        [WifiNetwork(ssid="", bssid="AA:BB:CC:DD:EE:09", signal_percent=44)]
    )
    assert len(rows) == 1
    assert rows[0].is_hidden is True
    assert rows[0].display_ssid == "(hidden network)"


def test_sort_connected_first_then_signal():
    current = CurrentConnection(ssid="Cafe", bssid="AA:BB:CC:DD:EE:02", signal_percent=20)
    rows = normalise_networks(
        [
            WifiNetwork(ssid="Home", bssid="AA:BB:CC:DD:EE:01", signal_percent=90),
            WifiNetwork(ssid="Cafe", bssid="AA:BB:CC:DD:EE:02", signal_percent=20),
            WifiNetwork(ssid="Work", bssid="AA:BB:CC:DD:EE:03", signal_percent=70),
        ],
        current,
    )
    assert [row.ssid for row in rows] == ["Cafe", "Home", "Work"]
    assert rows[0].is_connected is True
    assert [row.is_connected for row in rows[1:]] == [False, False]


def test_scan_result_marks_adapter_and_timestamp():
    source = CountingSource(
        [WifiNetwork(ssid="Home", bssid="AA:BB:CC:DD:EE:01", signal_percent=70)], adapter=ADAPTER
    )
    result = ScanService(source).scan()
    assert result.adapter is ADAPTER
    assert result.scanned_at is not None
    assert len(result.networks) == 1
    assert result.cached is False


def test_empty_scan_reports_warning():
    result = ScanService(CountingSource([])).scan()
    assert result.networks == []
    assert any("No networks" in warning for warning in result.warnings)


def test_auto_scan_throttle_uses_cache_without_calling_source():
    now = [100.0]
    source = CountingSource(
        [WifiNetwork(ssid="Home", bssid="AA:BB:CC:DD:EE:01", signal_percent=70)]
    )
    service = ScanService(source, min_interval_seconds=15, clock=lambda: now[0])
    first = service.scan(force=True)
    now[0] += 5
    cached = service.scan(force=False)
    assert source.scans == 1
    assert cached.cached is True
    assert cached.networks[0].ssid == first.networks[0].ssid

    now[0] += 15
    fresh = service.scan(force=False)
    assert source.scans == 2
    assert fresh.cached is False


def test_forced_scan_ignores_throttle():
    now = [100.0]
    source = CountingSource([])
    service = ScanService(source, clock=lambda: now[0])
    service.scan(force=False)
    service.scan(force=True)
    assert source.scans == 2


def test_cancel_is_cooperative():
    class Cancelled:
        def check_cancelled(self):
            raise ScanCancelled("stopped")

    source = CountingSource([])
    with pytest.raises(ScanCancelled):
        ScanService(source).scan(Cancelled())
    assert source.scans == 0


def test_current_connection_failure_is_a_warning_not_a_crash():
    class FlakySource(CountingSource):
        def current_connection(self):
            raise RuntimeError("adapter busy")

    result = ScanService(FlakySource([])).scan()
    assert any("current connection" in warning.lower() for warning in result.warnings)
