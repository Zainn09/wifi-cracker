"""Password recovery and saved-profile enumeration, using fakes only."""

from __future__ import annotations

import logging

import pytest

from core.backend import (
    FakeWlanBackend,
    NoKeyAvailableError,
    PermissionDeniedError,
    ProfileNotFoundError,
)
from core.models import RecoveryStatus, WifiNetwork
from core.network_manager import NetworkManager
from core.password_recovery import PasswordRecoveryService
from core.saved_profiles import SavedProfileService


def make_manager(profiles: dict[str, str | None], *, current: str | None = None) -> NetworkManager:
    networks = [
        WifiNetwork(ssid=name, bssid=f"AA:BB:CC:DD:EE:{index:02X}", signal_percent=70)
        for index, name in enumerate(profiles)
    ]
    fake = FakeWlanBackend(profiles=profiles, networks=networks)
    if current:
        fake.set_connected(current)
    return NetworkManager(backend=fake)


def test_recover_success_returns_masked_secret():
    service = PasswordRecoveryService(make_manager({"Home": "hunter2"}))
    result = service.recover("Home")
    assert result.status is RecoveryStatus.SUCCESS
    assert result.ok is True
    assert result.password is not None
    assert result.password.reveal() == "hunter2"
    assert "hunter2" not in str(result.password)
    assert "hunter2" not in repr(result.password)


def test_recover_missing_profile():
    service = PasswordRecoveryService(make_manager({"Home": "hunter2"}))
    result = service.recover("Missing")
    assert result.status is RecoveryStatus.NOT_FOUND
    assert result.ok is False
    assert result.password is None


def test_recover_open_network_has_no_key():
    service = PasswordRecoveryService(make_manager({"Cafe": None}))
    result = service.recover("Cafe")
    assert result.status is RecoveryStatus.NO_KEY
    assert "no stored key" in result.message.lower()


def test_recover_access_denied_is_reported():
    class DeniedBackend(FakeWlanBackend):
        def get_profile_key(self, interface_guid, profile_name):
            raise PermissionDeniedError("Access is denied.")

    manager = NetworkManager(backend=DeniedBackend(profiles={"Home": "hunter2"}))
    result = PasswordRecoveryService(manager).recover("Home")
    assert result.status is RecoveryStatus.ACCESS_DENIED
    assert result.password is None


@pytest.mark.parametrize(
    "error, expected",
    [
        (ProfileNotFoundError("gone"), RecoveryStatus.NOT_FOUND),
        (NoKeyAvailableError("none"), RecoveryStatus.NO_KEY),
        (RuntimeError("driver fault"), RecoveryStatus.ERROR),
    ],
)
def test_recover_maps_backend_errors(error, expected):
    class ErrorBackend(FakeWlanBackend):
        def get_profile_key(self, interface_guid, profile_name):
            raise error

    manager = NetworkManager(backend=ErrorBackend(profiles={"Home": "x"}))
    result = PasswordRecoveryService(manager).recover("Home")
    assert result.status is expected
    assert result.password is None


def test_recovery_never_writes_the_key_to_logs(caplog):
    service = PasswordRecoveryService(make_manager({"Home": "hunter2"}))
    with caplog.at_level(logging.DEBUG):
        logging.getLogger("wifi.test").debug("before recovery")
        result = service.recover("Home")
        logging.getLogger("wifi.test").debug("after recovery")
    assert result.password is not None
    assert "hunter2" not in caplog.text


def test_invalid_profile_name_is_rejected():
    service = PasswordRecoveryService(make_manager({"Home": "hunter2"}))
    result = service.recover("\x00bad")
    assert result.status is RecoveryStatus.ERROR
    assert "control" in result.message.lower()


def test_saved_profile_listing_marks_connected_and_summarises():
    manager = make_manager({"Home": "hunter2", "Cafe": None, "Office": "s3cret!"}, current="Cafe")
    service = SavedProfileService(manager)
    profiles = service.list_profiles()
    assert [profile.name for profile in profiles][0] == "Cafe"
    connected = [profile for profile in profiles if profile.is_connected]
    assert [profile.name for profile in connected] == ["Cafe"]

    summary = service.summary()
    assert summary["total"] == 3
    assert summary["with_password"] == 2
    assert summary["without_password"] == 1
    assert summary["connected"] == 1

    assert service.find("home") is not None
    assert service.find("nope") is None
    assert service.count() == 3


def test_saved_profiles_normalise_unknown_security_from_text():
    manager = make_manager({"Home": "hunter2"})
    profiles = SavedProfileService(manager).list_profiles()
    assert profiles[0].authentication == "WPA2-Personal"
    assert profiles[0].security.value == "WPA2-Personal"
