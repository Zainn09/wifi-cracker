"""Available Networks: scan, filter, sort, inspect and hand off to audit."""

from __future__ import annotations

from datetime import datetime

import customtkinter as ctk

from core.app_state import StateSnapshot
from core.models import ScanResult, SecurityType, WifiNetwork, signal_label
from ui import theme
from ui.views.base import BaseView
from ui.widgets import Badge, Card, DataTable, ProgressRow, TableColumn
from utils.threading_utils import (
    KIND_CANCELLED,
    KIND_ERROR,
    KIND_PROGRESS,
    KIND_RESULT,
    KIND_STARTED,
    TaskEvent,
)

_SCAN_KEY = "scan:networks"


class NetworksView(BaseView):
    key = "networks"
    title = "Available Networks"
    subtitle = "Scan nearby access points and inspect signal, band and security."
    icon = theme.NAV_ICONS["networks"]

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._networks: list[WifiNetwork] = []
        self._selected_key = ""
        self._auto_after: str | None = None
        self._hide_token = 0
        self._scanned_at: datetime | None = None
        self._last_scan_ref: ScanResult | None = None
        self._state_listening = False
        self._build()
        initial_scan = app.app_state.snapshot().scan or app.services.scan.last_result
        if initial_scan is not None:
            self._apply_scan(initial_scan)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        controls = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        controls.grid(row=0, column=0, sticky="ew")
        controls.grid_columnconfigure(2, weight=1)

        self.search_var = ctk.StringVar(value="")
        self.search = ctk.CTkEntry(
            controls,
            placeholder_text="Search SSID, BSSID or security…",
            textvariable=self.search_var,
            font=self.fonts.body,
            height=34,
            width=280,
            corner_radius=8,
            fg_color=theme.RAISED,
            border_color=theme.BORDER,
        )
        self.search.grid(row=0, column=0, sticky="w")
        self.search_var.trace_add("write", lambda *_args: self._apply_filter())

        self.scan_button = ctk.CTkButton(
            controls,
            text="Scan now",
            command=self.rescan,
            font=self.fonts.button,
            height=34,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
        )
        self.scan_button.grid(row=0, column=1, padx=(10, 0))

        self.auto_var = ctk.BooleanVar(value=bool(self.app.settings.auto_scan))
        self.auto_switch = ctk.CTkSwitch(
            controls,
            text="Auto-refresh",
            variable=self.auto_var,
            command=self._toggle_auto,
            font=self.fonts.small,
            text_color=theme.MUTED,
            progress_color=theme.ACCENT,
            button_color=theme.TEXT,
            button_hover_color=theme.WHITE,
            fg_color=theme.BORDER,
        )
        self.auto_switch.grid(row=0, column=3, padx=(16, 0))

        self.adapter_label = ctk.CTkLabel(
            controls,
            text="Adapter: checking…",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
        )
        self.adapter_label.grid(row=0, column=4, padx=(16, 0), sticky="e")

        self.progress = ProgressRow(
            self,
            fonts=self.fonts,
            on_cancel=lambda: self.app.cancel_task(_SCAN_KEY),
        )
        self.progress.grid(row=1, column=0, sticky="ew", pady=(12, 10))
        self.progress.grid_remove()

        body = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=3, uniform="net")
        body.grid_columnconfigure(1, weight=2, uniform="net")

        self.table_card = Card(
            body,
            title="Nearby networks",
            subtitle="One row per BSSID. Click a column header to sort.",
            padding=16,
            fonts=self.fonts,
        )
        self.table_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.table = DataTable(
            self.table_card.body,
            [
                TableColumn("ssid", "Network", 180),
                TableColumn("bssid", "BSSID", 138),
                TableColumn("signal", "Signal", 72, anchor="center"),
                TableColumn("band", "Band", 82),
                TableColumn("channel", "Ch", 46, anchor="center"),
                TableColumn("security", "Security", 128),
                TableColumn("status", "Status", 86, anchor="center"),
            ],
            height=14,
            empty_text="No networks yet. Select Scan now to look around.",
            fonts=self.fonts,
        )
        self.table.grid(row=0, column=0, sticky="nsew")
        self.table.on_select(self._on_select)
        self.table_card.body.grid_rowconfigure(0, weight=1)

        self.detail_card = Card(
            body,
            title="Network details",
            subtitle="Select a row to inspect it.",
            padding=18,
            fonts=self.fonts,
        )
        self.detail_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.detail_body = ctk.CTkFrame(
            self.detail_card.body, fg_color=theme.TRANSPARENT
        )
        self.detail_body.grid(row=0, column=0, sticky="nsew")
        self.detail_body.grid_columnconfigure(0, weight=1)
        self.detail_card.body.grid_rowconfigure(0, weight=1)
        self._render_detail(None)

    # ------------------------------------------------------------------ lifecycle
    def on_show(self) -> None:
        self.app.set_page_subtitle(self.subtitle)
        if not self._state_listening:
            self.app.app_state.add_listener(self._on_state)
            self._state_listening = True
        snapshot = self.app.app_state.snapshot()
        if snapshot.scan is not None and snapshot.scan is not self._last_scan_ref:
            self._apply_scan(snapshot.scan)
        self._schedule_auto()
        if not self._networks:
            self._start_scan(force=False)

    def on_hide(self) -> None:
        if self._state_listening:
            self.app.app_state.remove_listener(self._on_state)
            self._state_listening = False
        self._cancel_auto()

    def _on_state(self, snapshot: StateSnapshot) -> None:
        if snapshot.scan is not None and snapshot.scan is not self._last_scan_ref:
            self._apply_scan(snapshot.scan)

    def on_settings_changed(self) -> None:
        enabled = bool(self.app.settings.auto_scan)
        self.auto_var.set(enabled)
        if enabled and self.winfo_ismapped():
            self._schedule_auto()
        else:
            self._cancel_auto()

    def on_shortcut(self, action: str) -> bool:
        if action == "rescan":
            self.rescan()
            return True
        if action == "search":
            self.search.focus_set()
            return True
        if action == "escape":
            if str(self.search_var.get()):
                self.search_var.set("")
                return True
            return False
        return False

    def rescan(self) -> None:
        self._start_scan(force=True)

    # ------------------------------------------------------------------ scanning
    def _start_scan(self, *, force: bool) -> None:
        def worker(context):
            return self.app.services.scan.scan(context, force=force)

        started = self.app.start_task(_SCAN_KEY, worker)
        if started:
            self.scan_button.configure(state="disabled")
            self.progress.begin(
                "Scanning nearby networks…",
                indeterminate=True,
                on_cancel=lambda: self.app.cancel_task(_SCAN_KEY),
            )

    def handle_task_event(self, event: TaskEvent) -> None:
        if event.key != _SCAN_KEY:
            return
        if event.kind == KIND_STARTED:
            self.progress.begin(
                "Scanning nearby networks…",
                indeterminate=True,
                on_cancel=lambda: self.app.cancel_task(_SCAN_KEY),
            )
        elif event.kind == KIND_PROGRESS:
            self.progress.update(event.message or "Scanning…")
        elif event.kind == KIND_RESULT:
            self.scan_button.configure(state="normal")
            result = event.payload
            if isinstance(result, ScanResult):
                self._render_result(result)
                count = len(result.networks)
                suffix = " (cached)" if result.cached else ""
                self.progress.finish(f"Found {count:,} network(s){suffix}.")
                self._schedule_hide(1800)
                if self._auto_var_active():
                    self._schedule_auto()
            else:
                self.progress.finish("Scan complete.")
                self._schedule_hide(1400)
        elif event.kind == KIND_ERROR:
            self.scan_button.configure(state="normal")
            self.progress.fail(f"Scan failed: {event.error}")
            self.app.toast_message(f"Scan failed: {event.error}", kind="error")
            self.app.logger.error("SCAN", "Scan failed.", detail=event.error)
        elif event.kind == KIND_CANCELLED:
            self.scan_button.configure(state="normal")
            self.progress.finish("Scan cancelled.", kind="info")
            self._schedule_hide(1200)

    def _schedule_hide(self, delay_ms: int) -> None:
        self._hide_token += 1
        token = self._hide_token

        def hide() -> None:
            if token == self._hide_token:
                self.progress.hide()

        self.after(delay_ms, hide)

    def _apply_scan(self, result: ScanResult) -> None:
        self._last_scan_ref = result
        self._networks = list(result.networks)
        self._scanned_at = result.scanned_at
        adapter = result.adapter
        self.adapter_label.configure(
            text=f"Adapter: {adapter.display_name}" if adapter else "Adapter: unavailable"
        )
        subtitle = "One row per BSSID. Click a column header to sort."
        if result.scanned_at:
            stamp = result.scanned_at.strftime("%H:%M:%S")
            subtitle = f"Last scan at {stamp}" + (" · cached result" if result.cached else "")
        self.table_card.subtitle_label.configure(text=subtitle)
        self.table.set_empty_text(
            "No networks were reported. Move closer to an access point or check that "
            "Wi-Fi is enabled."
            if not self._networks
            else "No networks match the filter."
        )
        self._apply_filter()

    def _render_result(self, result: ScanResult) -> None:
        self._apply_scan(result)
        self.app.app_state.set_scan(result)
        self.app.set_last_scan(result.scanned_at or "No scan yet")
        if result.warnings:
            self.app.logger.warning(
                "SCAN", "Scan completed with warnings.", detail="; ".join(result.warnings)
            )
            self.app.toast_message(result.warnings[0], kind="warning")
        self.app.logger.log(
            "SCAN",
            f"Scan complete · {len(self._networks):,} network(s).",
            status="success",
        )

    def _apply_filter(self) -> None:
        needle = self.search_var.get().strip().casefold()
        rows = []
        for network in self._networks:
            if needle and needle not in (
                f"{network.display_ssid} {network.bssid} {network.security_label} "
                f"{network.band.value} {network.channel}"
            ).casefold():
                continue
            rows.append(
                {
                    "_iid": network.key,
                    "_tag": (
                        "connected"
                        if network.is_connected
                        else ("weak" if network.signal_percent < 40 else "")
                    ),
                    "ssid": network.display_ssid,
                    "bssid": network.bssid or "—",
                    "signal": f"{network.signal_percent}%" if network.signal_percent else "—",
                    "band": network.band.value,
                    "channel": network.channel if network.channel else "—",
                    "security": network.security_label,
                    "status": "Connected" if network.is_connected else "",
                }
            )
        self.table.set_rows(rows)
        if self._selected_key and self.table.tree.exists(self._selected_key):
            self.table.tree.selection_set(self._selected_key)

    # ------------------------------------------------------------------ selection
    def _on_select(self, row: dict | None) -> None:
        if not row:
            self._render_detail(None)
            return
        self._selected_key = str(row.get("_iid", ""))
        network = next(
            (item for item in self._networks if item.key == self._selected_key), None
        )
        self._render_detail(network)

    def _render_detail(self, network: WifiNetwork | None) -> None:
        for child in self.detail_body.winfo_children():
            child.destroy()
        if network is None:
            ctk.CTkLabel(
                self.detail_body,
                text="Select a network to see its BSSID, signal, band, channel and security.",
                font=self.fonts.small,
                text_color=theme.MUTED,
                wraplength=300,
                justify="left",
            ).grid(row=0, column=0, sticky="w")
            return

        row = 0
        ctk.CTkLabel(
            self.detail_body,
            text=network.display_ssid,
            font=self.fonts.h2,
            text_color=theme.TEXT,
            anchor="w",
            wraplength=320,
            justify="left",
        ).grid(row=row, column=0, sticky="w")
        row += 1

        badges = ctk.CTkFrame(self.detail_body, fg_color=theme.TRANSPARENT)
        badges.grid(row=row, column=0, sticky="w", pady=(6, 12))
        Badge(
            badges,
            text=network.security_label,
            kind="warning" if network.security is SecurityType.OPEN else "neutral",
            fonts=self.fonts,
        ).grid(row=0, column=0, padx=(0, 6))
        if network.is_connected:
            Badge(badges, text="Connected", kind="success", dot=True, fonts=self.fonts).grid(
                row=0, column=1, padx=(0, 6)
            )
        if network.is_hidden:
            Badge(badges, text="Hidden SSID", kind="info", fonts=self.fonts).grid(
                row=0, column=2
            )
        row += 1

        if network.security is SecurityType.OPEN:
            ctk.CTkLabel(
                self.detail_body,
                text="Open network: traffic is not encrypted by Wi-Fi. Avoid signing in.",
                font=self.fonts.small,
                text_color=theme.WARN,
                wraplength=320,
                justify="left",
            ).grid(row=row, column=0, sticky="w", pady=(0, 10))
            row += 1

        details = (
            ("Signal", f"{network.signal_percent}% · {signal_label(network.signal_percent)}"),
            ("BSSID", network.bssid or "—"),
            ("Band", network.band.value),
            ("Channel", str(network.channel) if network.channel else "—"),
            (
                "Frequency",
                f"{network.frequency_mhz:,} MHz" if network.frequency_mhz else "—",
            ),
            ("Encryption", network.encryption_label),
            ("Radio", network.radio_type or "—"),
            ("Profile", network.profile_name or "Not saved"),
        )
        for label, value in details:
            line = ctk.CTkFrame(self.detail_body, fg_color=theme.TRANSPARENT)
            line.grid(row=row, column=0, sticky="ew", pady=2)
            line.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(
                line,
                text=label,
                font=self.fonts.small,
                text_color=theme.FAINT,
                width=82,
                anchor="w",
            ).grid(row=0, column=0, sticky="w")
            ctk.CTkLabel(
                line,
                text=value,
                font=(
                    self.fonts.mono_small
                    if label == "BSSID"
                    else self.fonts.small
                ),
                text_color=theme.TEXT,
                anchor="w",
                wraplength=220,
                justify="left",
            ).grid(row=0, column=1, sticky="w")
            row += 1

        buttons = ctk.CTkFrame(self.detail_body, fg_color=theme.TRANSPARENT)
        buttons.grid(row=row, column=0, sticky="w", pady=(14, 0))
        ctk.CTkButton(
            buttons,
            text="Copy SSID",
            command=lambda: self._copy(network.display_ssid, "SSID"),
            width=96,
            height=30,
            corner_radius=7,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            font=self.fonts.small_bold,
        ).grid(row=0, column=0, padx=(0, 6))
        ctk.CTkButton(
            buttons,
            text="Copy BSSID",
            command=lambda: self._copy(network.bssid, "BSSID"),
            width=96,
            height=30,
            corner_radius=7,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            font=self.fonts.small_bold,
        ).grid(row=0, column=1, padx=(0, 6))
        ctk.CTkButton(
            buttons,
            text="Audit network",
            command=lambda net=network: self.app.open_audit_for(net),
            width=112,
            height=30,
            corner_radius=7,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
        ).grid(row=0, column=2)

    def _copy(self, value: str, label: str) -> None:
        if not value:
            self.app.toast_message(f"No {label} to copy for this network.", kind="warning")
            return
        self.app.clipboard.copy(value)
        self.app.toast_message(
            f"{label} copied. Clipboard clears in {self.app.clipboard.clear_after_seconds}s."
        )

    # ------------------------------------------------------------------ auto refresh
    def _auto_var_active(self) -> bool:
        try:
            return bool(self.auto_var.get())
        except Exception:
            return False

    def _toggle_auto(self) -> None:
        enabled = self._auto_var_active()
        self.app.settings.auto_scan = enabled
        if enabled:
            self._schedule_auto()
            self.app.toast_message(
                f"Auto-refresh on · every {self.app.settings.scan_interval_seconds}s "
                "(15s minimum)."
            )
        else:
            self._cancel_auto()

    def _schedule_auto(self) -> None:
        self._cancel_auto()
        if not self._auto_var_active():
            return
        delay = max(15_000, int(self.app.settings.scan_interval_seconds) * 1000)
        self._auto_after = self.after(delay, self._auto_tick)

    def _cancel_auto(self) -> None:
        if self._auto_after is not None:
            try:
                self.after_cancel(self._auto_after)
            except Exception:
                pass
            self._auto_after = None

    def _auto_tick(self) -> None:
        self._auto_after = None
        if self.winfo_ismapped() and self._auto_var_active():
            self._start_scan(force=False)
            self._schedule_auto()
