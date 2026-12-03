"""Backend selection plus adapter/connection state.

The GUI and services never instantiate a backend directly: they ask this manager.
It prefers the native WLAN API and transparently falls back to ``netsh`` when the
native wrapper cannot open the service, so a driver quirk never blocks the app.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence

from core.backend import (
    BackendError,
    WlanBackend,
    WlanUnavailableError,
    PermissionDeniedError,
)
from core.models import AdapterInfo, CurrentConnection, SavedProfile, WifiNetwork
from core.netsh_backend import NetshBackend
from core.wlan_api import WlanApiBackend

BackendFactory = Callable[[], WlanBackend]


class NetworkManager:
    """Owns exactly one live backend and the currently selected wireless adapter."""

    def __init__(
        self,
        factories: Sequence[tuple[str, BackendFactory]] | None = None,
        *,
        backend: WlanBackend | None = None,
    ) -> None:
        self._factories: list[tuple[str, BackendFactory]] = list(
            factories
            if factories is not None
            else (("wlanapi", WlanApiBackend), ("netsh", NetshBackend))
        )
        self._backend: WlanBackend | None = backend
        self._adapters: list[AdapterInfo] = []
        self._adapter: AdapterInfo | None = None
        self._errors: list[str] = []
        self._lock = threading.RLock()
        self._closed = False

    # ------------------------------------------------------------------ lifecycle
    def open(self) -> AdapterInfo | None:
        """Select the first working backend and adapter. Idempotent."""
        with self._lock:
            self._ensure_not_closed()
            if self._backend is None:
                self._errors.clear()
                for name, factory in self._factories:
                    try:
                        candidate = factory()
                    except Exception as exc:  # backend init failures vary by driver
                        self._errors.append(f"{name}: {exc}")
                        continue
                    self._backend = candidate
                    break
            if self._backend is None:
                detail = "; ".join(self._errors) or "no WLAN backend is available"
                raise WlanUnavailableError(
                    f"Wi-Fi could not be started ({detail}). Check that the WLAN "
                    "AutoConfig service is running and the adapter is enabled."
                )
            self.refresh_adapters()
            return self._adapter

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            backend, self._backend = self._backend, None
        if backend is not None:
            try:
                backend.close()
            except Exception:
                # Closing must never block app shutdown.
                pass

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def backend(self) -> WlanBackend:
        with self._lock:
            if self._backend is None:
                self.open()
            assert self._backend is not None
            return self._backend

    @property
    def backend_name(self) -> str:
        return getattr(self.backend, "name", "unknown")

    @property
    def errors(self) -> list[str]:
        return list(self._errors)

    # ------------------------------------------------------------------ adapters
    def refresh_adapters(self) -> list[AdapterInfo]:
        with self._lock:
            backend = self.backend
            self._adapters = list(backend.list_interfaces())
            if not self._adapters:
                self._adapter = None
                return []
            selected_guid = self._adapter.guid if self._adapter else ""
            match = next(
                (adapter for adapter in self._adapters if adapter.guid == selected_guid), None
            )
            if match is None:
                match = next(
                    (
                        adapter
                        for adapter in self._adapters
                        if adapter.is_connected or adapter.state.startswith("connected")
                    ),
                    self._adapters[0],
                )
            self._adapter = match
            return list(self._adapters)

    def select_adapter(self, guid: str) -> AdapterInfo:
        with self._lock:
            if not self._adapters:
                self.refresh_adapters()
            for adapter in self._adapters:
                if adapter.guid == guid:
                    self._adapter = adapter
                    return adapter
            raise BackendError(f"Adapter '{guid}' was not found.")

    @property
    def adapters(self) -> list[AdapterInfo]:
        with self._lock:
            if not self._adapters:
                self.refresh_adapters()
            return list(self._adapters)

    @property
    def adapter(self) -> AdapterInfo | None:
        with self._lock:
            if self._adapter is None:
                self.refresh_adapters()
            return self._adapter

    def require_adapter(self) -> AdapterInfo:
        adapter = self.adapter
        if adapter is None:
            raise WlanUnavailableError(
                "No wireless adapter was found. Enable Wi-Fi and try again."
            )
        return adapter

    # ------------------------------------------------------------------ connection
    def current_connection(self) -> CurrentConnection | None:
        adapter = self.adapter
        if adapter is None:
            return None
        return self.backend.current_connection(adapter.guid)

    def scan_networks(self) -> list[WifiNetwork]:
        adapter = self.require_adapter()
        return self.backend.scan_networks(adapter.guid)

    # ------------------------------------------------------------------ profiles
    def list_profiles(self) -> list[SavedProfile]:
        adapter = self.require_adapter()
        return self.backend.list_profiles(adapter.guid)

    def get_profile_xml(self, profile_name: str, *, plaintext: bool = False) -> str:
        adapter = self.require_adapter()
        return self.backend.get_profile_xml(adapter.guid, profile_name, plaintext=plaintext)

    def get_profile_key(self, profile_name: str) -> str | None:
        adapter = self.require_adapter()
        return self.backend.get_profile_key(adapter.guid, profile_name)

    # ------------------------------------------------------------------ mutations
    def set_profile(self, xml: str, *, overwrite: bool = False) -> None:
        adapter = self.require_adapter()
        self.backend.set_profile(adapter.guid, xml, overwrite=overwrite)

    def delete_profile(self, profile_name: str) -> None:
        adapter = self.require_adapter()
        self.backend.delete_profile(adapter.guid, profile_name)

    def connect(self, ssid: str, profile_name: str, bssid: str = "") -> None:
        adapter = self.require_adapter()
        self.backend.connect(adapter.guid, ssid, profile_name, bssid)

    def disconnect(self) -> None:
        adapter = self.require_adapter()
        self.backend.disconnect(adapter.guid)

    # ------------------------------------------------------------------ diagnostics
    def health(self) -> dict[str, object]:
        """Cheap status snapshot for the dashboard; never raises."""
        snapshot: dict[str, object] = {
            "backend": getattr(self._backend, "name", "none"),
            "adapter": None,
            "connected": None,
            "error": "",
        }
        try:
            adapter = self.adapter
            snapshot["adapter"] = adapter.display_name if adapter else None
            connection = self.current_connection()
            snapshot["connected"] = connection.ssid if connection else None
        except (BackendError, PermissionDeniedError) as exc:
            snapshot["error"] = str(exc)
        except Exception as exc:  # never let a diagnostic crash the UI pump
            snapshot["error"] = f"{type(exc).__name__}: {exc}"
        return snapshot

    def _ensure_not_closed(self) -> None:
        if self._closed:
            raise WlanUnavailableError("The network manager has been closed.")
