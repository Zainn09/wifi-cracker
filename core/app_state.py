"""Single source of truth shared by the dashboard, scanner and profile views.

Services stay independent; the UI copies their latest results here on the Tk
thread. Views derive their numbers from one snapshot, so counts cannot drift and
no page needs to re-scan to refresh its statistics. Listeners are invoked on the
thread that updated the state (always Tk in this app).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable

from core.models import SavedProfile, ScanResult, SecurityType, WifiNetwork


@dataclass(frozen=True)
class StateSnapshot:
    """Immutable view of the latest shared results."""

    scan: ScanResult | None = None
    profiles: tuple[SavedProfile, ...] = ()
    profiles_loaded: bool = False
    health: dict = field(default_factory=dict)
    revision: int = 0

    @property
    def networks(self) -> tuple[WifiNetwork, ...]:
        return tuple(self.scan.networks) if self.scan is not None else ()

    @property
    def network_count(self) -> int:
        return len(self.scan.networks) if self.scan is not None else 0

    @property
    def open_networks(self) -> tuple[WifiNetwork, ...]:
        return tuple(
            network
            for network in self.networks
            if network.security is SecurityType.OPEN
        )

    @property
    def connected(self) -> str:
        value = self.health.get("connected")
        if value:
            return str(value)
        found = self.scan.connected if self.scan is not None else None
        return found.ssid if found is not None else ""

    @property
    def adapter(self) -> str:
        value = self.health.get("adapter")
        if value:
            return str(value)
        adapter = self.scan.adapter if self.scan is not None else None
        return getattr(adapter, "display_name", "") if adapter is not None else ""

    @property
    def profile_count(self) -> int:
        return len(self.profiles)

    @property
    def connected_profiles(self) -> int:
        return sum(1 for profile in self.profiles if profile.is_connected)

    @property
    def last_scan(self):
        return self.scan.scanned_at if self.scan is not None else None


class AppState:
    """Mutable store with change notifications for the UI layer."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._scan: ScanResult | None = None
        self._profiles: tuple[SavedProfile, ...] = ()
        self._profiles_loaded = False
        self._health: dict = {}
        self._revision = 0
        self._listeners: list[Callable[[StateSnapshot], None]] = []

    # ------------------------------------------------------------------ updates
    def set_scan(self, scan: ScanResult | None, *, notify: bool = True) -> None:
        with self._lock:
            self._scan = scan
        if notify:
            self._notify()

    def set_profiles(
        self, profiles: list[SavedProfile] | tuple[SavedProfile, ...]
    ) -> None:
        with self._lock:
            self._profiles = tuple(profiles)
            self._profiles_loaded = True
        self._notify()

    def set_health(self, health: dict) -> None:
        with self._lock:
            self._health = dict(health or {})
        self._notify()

    def invalidate_profiles(self) -> None:
        with self._lock:
            self._profiles_loaded = False
        self._notify()

    # ------------------------------------------------------------------ readers
    def snapshot(self) -> StateSnapshot:
        with self._lock:
            return StateSnapshot(
                scan=self._scan,
                profiles=self._profiles,
                profiles_loaded=self._profiles_loaded,
                health=dict(self._health),
                revision=self._revision,
            )

    @property
    def profiles_loaded(self) -> bool:
        with self._lock:
            return self._profiles_loaded

    # ------------------------------------------------------------------ listeners
    def add_listener(self, callback: Callable[[StateSnapshot], None]) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[StateSnapshot], None]) -> None:
        with self._lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def _notify(self) -> None:
        with self._lock:
            self._revision += 1
            snapshot = StateSnapshot(
                scan=self._scan,
                profiles=self._profiles,
                profiles_loaded=self._profiles_loaded,
                health=dict(self._health),
                revision=self._revision,
            )
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(snapshot)
            except Exception:
                # A broken listener must not break the state update.
                pass
