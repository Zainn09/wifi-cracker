"""netsh fallback parsing is tested against captured-style text, never a live shell."""

from __future__ import annotations

import subprocess

import pytest

from core.backend import BackendError, NoKeyAvailableError, PermissionDeniedError
from core.models import SecurityType
from core.netsh_backend import NetshBackend


class FakeCompleted:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout.encode("utf-8")
        self.stderr = stderr.encode("utf-8")


INTERFACES = """\
There is 1 interface on the system:

    Name                   : Wi-Fi
    Description            : Intel(R) Wi-Fi 6 AX201 160MHz
    GUID                   : dcf90090-5b6d-4293-a097-845c3c346bf3
    Physical address       : aa:bb:cc:dd:ee:ff
    State                  : connected
    SSID                   : Home
    BSSID                  : aa:bb:cc:dd:ee:01
    Network type           : Infrastructure
    Radio type             : 802.11ac
    Authentication         : WPA2-Personal
    Cipher                 : CCMP
    Connection mode        : Profile
    Signal                 : 88%
    Profile                : Home
"""

NETWORKS = """\
Interface name : Wi-Fi
There are 2 networks visible.

SSID 1 : Home
    Network type            : Infrastructure
    Authentication          : WPA2-Personal
    Encryption              : CCMP
    BSSID 1                 : aa:bb:cc:dd:ee:01
         Signal             : 88%
         Radio type         : 802.11ac
         Channel            : 36

SSID 2 : Cafe
    Network type            : Infrastructure
    Authentication          : Open
    Encryption              : None
    BSSID 1                 : aa:bb:cc:dd:ee:02
         Signal             : 42%
         Radio type         : 802.11n
         Channel            : 6
    BSSID 2                 : aa:bb:cc:dd:ee:03
         Signal             : 91%
         Radio type         : 802.11n
         Channel            : 11
"""

PROFILES = """\
Profiles on interface Wi-Fi:

Group policy profiles (read only)
---------------------------------
    <None>

User profiles
-------------
    All User Profile     : Home
    All User Profile     : Cafe
"""

HOME_PROFILE = """\
Profile Home on interface Wi-Fi:

Applied: All User Profile

Profile information
-------------------
    Version                : 1
    Type                   : Wireless LAN
    Name                   : Home
    Control options        :
        Connection mode    : Connect automatically

Connectivity settings
----------------------
    Number of SSIDs        : 1
    SSID name              : "Home"
    Network type           : Infrastructure
    Radio type             : [ Any Radio Type ]
    Vendor extension          : Not present

Security settings
----------------------
    Authentication         : WPA2-Personal
    Cipher                 : CCMP
    Security key           : Present
"""

HOME_PROFILE_KEY = """\
    Security settings
    ----------------------
        Authentication         : WPA2-Personal
        Cipher                 : CCMP
        Security key           : Present
        Key Content            : hunter2
"""


@pytest.fixture
def backend(monkeypatch):
    responses: dict[tuple[str, ...], FakeCompleted] = {}

    def fake_run(command, **kwargs):
        assert isinstance(command, list), "commands must never be shell strings"
        args = tuple(command[2:])
        response = responses.get(args)
        if response is None:
            raise AssertionError(f"unexpected netsh args: {args}")
        return response

    monkeypatch.setattr(subprocess, "run", fake_run)
    instance = NetshBackend()

    def respond(*args: str, result: FakeCompleted) -> None:
        responses[tuple(args)] = result

    instance.respond = respond  # type: ignore[attr-defined]
    return instance


def test_interfaces_and_current_connection(backend):
    backend.respond("show", "interfaces", result=FakeCompleted(stdout=INTERFACES))
    adapters = backend.list_interfaces()
    assert len(adapters) == 1
    assert adapters[0].name == "Wi-Fi"
    assert adapters[0].is_connected is True
    assert adapters[0].guid == "dcf90090-5b6d-4293-a097-845c3c346bf3"

    current = backend.current_connection(adapters[0].guid)
    assert current is not None
    assert current.ssid == "Home"
    assert current.bssid == "AA:BB:CC:DD:EE:01"
    assert current.signal_percent == 88
    assert current.authentication == "WPA2-Personal"
    assert current.security is SecurityType.WPA2_PERSONAL


def test_scan_groups_bssids_and_marks_connected(backend):
    backend.respond("show", "interfaces", result=FakeCompleted(stdout=INTERFACES))
    backend.respond("show", "networks", "mode=bssid", result=FakeCompleted(stdout=NETWORKS))

    rows = backend.scan_networks("dcf90090-5b6d-4293-a097-845c3c346bf3")
    assert len(rows) == 3
    home = next(row for row in rows if row.ssid == "Home")
    assert home.bssid == "AA:BB:CC:DD:EE:01"
    assert home.signal_percent == 88
    assert home.channel == 36
    assert home.frequency_mhz == 5180
    assert home.is_connected is True

    cafe = [row for row in rows if row.ssid == "Cafe"]
    assert {row.bssid for row in cafe} == {"AA:BB:CC:DD:EE:02", "AA:BB:CC:DD:EE:03"}
    assert all(row.security is SecurityType.OPEN for row in cafe)
    assert all(row.is_connected is False for row in cafe)


def test_list_profiles_reads_details(backend):
    backend.respond("show", "interfaces", result=FakeCompleted(stdout=INTERFACES))
    backend.respond("show", "profiles", result=FakeCompleted(stdout=PROFILES))
    backend.respond("show", "profile", "name=Home", result=FakeCompleted(stdout=HOME_PROFILE))
    backend.respond("show", "profile", "name=Cafe", result=FakeCompleted(stdout=HOME_PROFILE))

    rows = backend.list_profiles("dcf90090-5b6d-4293-a097-845c3c346bf3")
    assert [row.name for row in rows] == ["Cafe", "Home"]
    home = next(row for row in rows if row.name == "Home")
    assert home.authentication == "WPA2-Personal"
    assert home.encryption == "CCMP"
    assert home.has_password is True
    assert home.is_connected is True


def test_profile_key_parsing_and_missing_key(backend):
    backend.respond(
        "show", "profile", "name=Home", "key=clear", result=FakeCompleted(stdout=HOME_PROFILE_KEY)
    )
    assert backend.get_profile_key("guid", "Home") == "hunter2"

    backend.respond(
        "show", "profile", "name=Cafe", "key=clear", result=FakeCompleted(stdout=HOME_PROFILE)
    )
    with pytest.raises(NoKeyAvailableError):
        backend.get_profile_key("guid", "Cafe")


def test_error_output_is_typed(backend):
    backend.respond(
        "show",
        "interfaces",
        result=FakeCompleted(returncode=1, stderr="Access is denied."),
    )
    with pytest.raises(PermissionDeniedError):
        backend.list_interfaces()

    backend.respond(
        "show",
        "profiles",
        result=FakeCompleted(returncode=1, stderr="Some other failure"),
    )
    with pytest.raises(BackendError):
        backend.list_profiles("guid")


def test_set_profile_requires_native_backend(backend):
    with pytest.raises(BackendError):
        backend.set_profile("guid", "<WLANProfile/>", overwrite=True)
