"""Unit tests for shared AppState and StateSnapshot."""

from __future__ import annotations

from datetime import datetime, timezone

from core.app_state import AppState, StateSnapshot
from core.models import AdapterInfo, SavedProfile, ScanResult, SecurityType, WifiNetwork


def test_initial_snapshot_defaults():
    state = AppState()
    snap = state.snapshot()
    assert isinstance(snap, StateSnapshot)
    assert snap.scan is None
    assert snap.profiles == ()
    assert snap.profiles_loaded is False
    assert snap.health == {}
    assert snap.revision == 0
    assert snap.network_count == 0
    assert snap.open_networks == ()
    assert snap.connected == ""
    assert snap.adapter == ""
    assert snap.profile_count == 0
    assert snap.connected_profiles == 0
    assert snap.last_scan is None


def test_scan_and_health_derive_consistent_counts():
    state = AppState()
    now = datetime.now(timezone.utc)
    adapter = AdapterInfo(guid="{1}", name="Wi-Fi", description="Intel AX210")
    networks = [
        WifiNetwork(
            ssid="HomeNet",
            bssid="AA:BB:CC:DD:EE:01",
            signal_percent=88,
            security=SecurityType.WPA2_PERSONAL,
            is_connected=True,
        ),
        WifiNetwork(
            ssid="CafeGuest",
            bssid="AA:BB:CC:DD:EE:02",
            signal_percent=52,
            security=SecurityType.OPEN,
        ),
    ]
    scan = ScanResult(networks=networks, scanned_at=now, adapter=adapter)
    state.set_scan(scan)

    snap = state.snapshot()
    assert snap.revision == 1
    assert snap.network_count == 2
    assert len(snap.open_networks) == 1
    assert snap.open_networks[0].ssid == "CafeGuest"
    assert snap.connected == "HomeNet"
    assert snap.adapter == "Intel AX210"
    assert snap.last_scan == now

    # Health overrides connected/adapter when present.
    state.set_health({"adapter": "Override Adapter", "connected": "WorkNet"})
    snap = state.snapshot()
    assert snap.revision == 2
    assert snap.adapter == "Override Adapter"
    assert snap.connected == "WorkNet"


def test_profiles_and_invalidation():
    state = AppState()
    profiles = [
        SavedProfile(name="HomeNet", is_connected=True),
        SavedProfile(name="Travel", is_connected=False),
    ]
    state.set_profiles(profiles)
    snap = state.snapshot()
    assert state.profiles_loaded is True
    assert snap.profiles_loaded is True
    assert snap.profile_count == 2
    assert snap.connected_profiles == 1

    state.invalidate_profiles()
    assert state.profiles_loaded is False
    assert state.snapshot().profiles_loaded is False


def test_listeners_receive_snapshots_and_errors_are_isolated():
    state = AppState()
    seen: list[int] = []

    def broken(_snap: StateSnapshot) -> None:
        raise RuntimeError("boom")

    def ok(snap: StateSnapshot) -> None:
        seen.append(snap.revision)

    state.add_listener(broken)
    state.add_listener(ok)
    state.add_listener(ok)  # duplicate registration ignored

    state.set_scan(ScanResult(), notify=False)
    assert seen == []

    state.set_health({"connected": "Net"})
    assert seen == [1]

    state.remove_listener(ok)
    state.set_profiles([])
    assert seen == [1]
