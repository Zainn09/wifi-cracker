"""Scan orchestration: normalisation, merge, ordering, throttling and cancellation.

The backend already returns structured networks; this service makes the result
presentable and safe for the UI: one row per BSSID, connected network first,
missing radio details filled from duplicate sightings, and a 15 s scan floor so
auto-refresh cannot hammer the driver.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone
from typing import Protocol

from config import MIN_SCAN_INTERVAL_SECONDS
from core.models import AdapterInfo, CurrentConnection, ScanResult, WifiNetwork


class ScanCancelled(Exception):
    """Raised when the caller's task context asks to stop a scan."""


class ScanSource(Protocol):
    def scan_networks(self) -> list[WifiNetwork]: ...

    def current_connection(self) -> CurrentConnection | None: ...

    @property
    def adapter(self) -> AdapterInfo | None: ...


class ScanService:
    def __init__(
        self,
        source: ScanSource,
        *,
        min_interval_seconds: int = MIN_SCAN_INTERVAL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._min_interval = max(MIN_SCAN_INTERVAL_SECONDS, int(min_interval_seconds))
        self._clock = clock
        self._last_started: float | None = None
        self._last_result: ScanResult | None = None

    @property
    def min_interval_seconds(self) -> int:
        return self._min_interval

    @property
    def last_result(self) -> ScanResult | None:
        return self._last_result

    def scan(self, context=None, *, force: bool = True) -> ScanResult:
        """Run a scan unless throttled.

        ``force=True`` is used by the manual Refresh button; auto-refresh passes
        ``force=False`` so it obeys the configured interval floor.
        """
        _check_cancelled(context)
        now = self._clock()
        if (
            not force
            and self._last_result is not None
            and self._last_started is not None
            and now - self._last_started < self._min_interval
        ):
            return replace(self._last_result, cached=True)

        self._last_started = now
        warnings: list[str] = []
        try:
            current = self._source.current_connection()
        except Exception as exc:  # current connection is a hint, not a requirement
            current = None
            warnings.append(f"Could not read the current connection: {exc}")
        _check_cancelled(context)

        networks = self._source.scan_networks()
        _check_cancelled(context)
        merged = normalise_networks(networks, current)
        adapter = self._source.adapter

        result = ScanResult(
            networks=merged,
            scanned_at=datetime.now(timezone.utc).astimezone(),
            adapter=adapter,
            warnings=warnings,
            cached=False,
        )
        if not merged:
            result.warnings.append(
                "No networks were reported. Move closer to an access point or check that "
                "Wi-Fi is enabled."
            )
        self._last_result = result
        return result


def normalise_networks(
    networks: list[WifiNetwork], current: CurrentConnection | None = None
) -> list[WifiNetwork]:
    """Merge duplicate (SSID, BSSID) rows and apply connected/sort rules."""
    merged: dict[tuple[str, str], WifiNetwork] = {}
    for network in networks:
        key = (network.ssid, network.bssid.upper())
        existing = merged.get(key)
        if existing is None:
            merged[key] = _copy_network(network)
        else:
            merged[key] = _merge_pair(existing, network)

    # A row without a BSSID is only kept when no concrete BSSID exists for the SSID.
    concrete_ssids = {ssid for (ssid, bssid) in merged if bssid}
    rows = [
        network
        for (ssid, bssid), network in merged.items()
        if bssid or ssid not in concrete_ssids
    ]

    for network in rows:
        network.bssid = network.bssid.upper()
        network.is_hidden = not network.ssid
        network.is_connected = _matches_current(network, current)
        network.signal_percent = max(0, min(100, network.signal_percent))

    rows.sort(
        key=lambda network: (
            0 if network.is_connected else 1,
            -network.signal_percent,
            network.ssid.casefold(),
            network.bssid,
        )
    )
    return rows


def _copy_network(network: WifiNetwork) -> WifiNetwork:
    return WifiNetwork(
        ssid=network.ssid,
        bssid=network.bssid.upper(),
        signal_percent=network.signal_percent,
        rssi=network.rssi,
        authentication=network.authentication,
        encryption=network.encryption,
        security=network.security,
        channel=network.channel,
        frequency_mhz=network.frequency_mhz,
        band=network.band,
        radio_type=network.radio_type,
        is_connected=network.is_connected,
        is_hidden=network.is_hidden or not network.ssid,
        profile_name=network.profile_name,
        bss_type=network.bss_type,
    )


def _merge_pair(left: WifiNetwork, right: WifiNetwork) -> WifiNetwork:
    """Keep the strongest sighting but fill every field the other one knows."""
    strongest, other = (
        (right, left) if right.signal_percent > left.signal_percent else (left, right)
    )
    merged = _copy_network(strongest)
    for field in (
        "bssid",
        "authentication",
        "encryption",
        "channel",
        "frequency_mhz",
        "radio_type",
        "profile_name",
        "bss_type",
    ):
        if not getattr(merged, field) and getattr(other, field):
            setattr(merged, field, getattr(other, field))
    if merged.rssi is None and other.rssi is not None:
        merged.rssi = other.rssi
    return merged


def _matches_current(network: WifiNetwork, current: CurrentConnection | None) -> bool:
    if current is None or network.ssid != current.ssid:
        return False
    if current.bssid and network.bssid:
        return current.bssid.upper() == network.bssid.upper()
    return True


def _check_cancelled(context) -> None:
    if context is None:
        return
    check = getattr(context, "check_cancelled", None)
    if callable(check):
        check()
        return
    event = getattr(context, "cancel_event", None)
    if event is not None and event.is_set():
        raise ScanCancelled("Scan cancelled.")
    if getattr(context, "is_cancelled", None) and context.is_cancelled():
        raise ScanCancelled("Scan cancelled.")
