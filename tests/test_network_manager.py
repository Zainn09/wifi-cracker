"""Backend selection and adapter state, exercised with fakes."""

from __future__ import annotations

import pytest

from core.backend import FakeWlanBackend, WlanUnavailableError
from core.models import AdapterInfo, CurrentConnection, WifiNetwork
from core.network_manager import NetworkManager


def test_falls_back_to_second_backend():
    calls: list[str] = []

    def broken():
        calls.append("native")
        raise WlanUnavailableError("service stopped")

    fake = FakeWlanBackend()

    def working():
        calls.append("netsh")
        return fake

    manager = NetworkManager(factories=[("native", broken), ("netsh", working)])
    adapter = manager.open()
    assert calls == ["native", "netsh"]
    assert adapter is not None
    assert manager.backend_name == "fake"
    assert any("service stopped" in error for error in manager.errors)
    manager.close()


def test_all_backends_failing_raises_actionable_error():
    def broken():
        raise WlanUnavailableError("no adapter")

    manager = NetworkManager(factories=[("native", broken), ("netsh", broken)])
    with pytest.raises(WlanUnavailableError) as excinfo:
        manager.open()
    assert "no adapter" in str(excinfo.value)
    assert "AutoConfig" in str(excinfo.value)


def test_adapter_selection_prefers_connected_adapter():
    interfaces = [
        AdapterInfo(guid="{A}", name="Wi-Fi 1", state="disconnected"),
        AdapterInfo(guid="{B}", name="Wi-Fi 2", state="connected"),
    ]
    fake = FakeWlanBackend(interfaces=interfaces)
    manager = NetworkManager(backend=fake)
    assert manager.require_adapter().guid == "{B}"

    manager.select_adapter("{A}")
    assert manager.require_adapter().guid == "{A}"

    with pytest.raises(Exception):
        manager.select_adapter("{missing}")


def test_current_connection_and_profile_passthrough():
    fake = FakeWlanBackend(
        networks=[WifiNetwork(ssid="Home", bssid="AA:BB:CC:DD:EE:01", signal_percent=80)],
        profiles={"Home": "hunter2"},
    )
    fake.set_connected("Home", "AA:BB:CC:DD:EE:01")
    manager = NetworkManager(backend=fake)

    assert manager.current_connection() is not None
    assert manager.current_connection().ssid == "Home"
    assert manager.get_profile_key("Home") == "hunter2"
    manager.connect("Home", "Home", "AA:BB:CC:DD:EE:01")
    assert fake.connect_calls[-1] == ("Home", "Home")
    manager.disconnect()
    assert fake.disconnect_calls == 1


def test_close_is_idempotent_and_backend_closed():
    fake = FakeWlanBackend()
    manager = NetworkManager(backend=fake)
    manager.open()
    manager.close()
    manager.close()
    assert fake.closed is True
    with pytest.raises(WlanUnavailableError):
        manager.open()


def test_health_never_raises():
    class ExplodingBackend:
        name = "boom"

        def list_interfaces(self):
            raise RuntimeError("driver exploded")

        def close(self):
            pass

    manager = NetworkManager(backend=ExplodingBackend())
    health = manager.health()
    assert health["backend"] == "boom"
    assert "driver exploded" in str(health["error"])
