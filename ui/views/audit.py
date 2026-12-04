"""Authorized Security Audit: target selection, attestation and gated runs.

Offline mode scores candidate strings with :class:`OfflineAuditor` and cannot touch
the WLAN backend. Live mode requires an ownership attestation, an exact typed SSID,
an explicit single-shot confirmation and a short-lived token before one candidate is
checked. Results are shown in a compact summary and, in the next milestone, a dialog.
"""

from __future__ import annotations

import textwrap
from itertools import islice
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from config import LIVE_ATTEMPT_BUDGET, MAX_DICTIONARY_BYTES
from core.app_state import StateSnapshot
from core.authorization import AuthorizationError, AuthorizationToken
from core.models import (
    AuditReport,
    AuditStatus,
    ScanResult,
    WifiNetwork,
    signal_label,
)
from ui import theme
from ui.results_dialog import AuditResultsDialog
from ui.views.base import BaseView
from ui.widgets import Badge, Card, ProgressRow
from utils.threading_utils import (
    KIND_CANCELLED,
    KIND_ERROR,
    KIND_PROGRESS,
    KIND_RESULT,
    TaskEvent,
)
from utils.validators import (
    ValidationError,
    validate_bssid,
    validate_import_file,
    validate_ssid,
    validate_wpa_key,
)

_SCAN_KEY = "audit:scan"
_OFFLINE_KEY = "audit:offline"
_LIVE_KEY = "audit:live"
_MANUAL = "Manual entry"
_GENERATOR_SOURCE = "Generator settings"
_DICTIONARY_SOURCE = "Dictionary file"

_STATUS_KIND = {
    AuditStatus.COMPLETED: "info",
    AuditStatus.VERIFIED: "success",
    AuditStatus.NOT_VERIFIED: "warning",
    AuditStatus.CANCELLED: "neutral",
    AuditStatus.FAILED: "error",
    AuditStatus.REFUSED: "warning",
}


class AuditView(BaseView):
    key = "audit"
    title = "Authorized Security Audit"
    subtitle = "Offline policy analysis plus one gated, permission-based check."
    icon = theme.NAV_ICONS["audit"]

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._targets: dict[str, WifiNetwork] = {}
        self._networks: list[WifiNetwork] = []
        self._token: AuthorizationToken | None = None
        self._last_report: AuditReport | None = None
        self._busy = False
        self._scan_requested = False
        self._source_path: Path | None = None
        self._show_candidate = False
        self._results_dialog: AuditResultsDialog | None = None
        self._last_scan_ref: ScanResult | None = None
        self._state_listening = False
        self._pending_target_key: str = ""
        self._build()
        self._populate_from_scan(app.app_state.snapshot().scan or app.services.scan.last_result)
        self._apply_mode()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_target_card()

        body = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        body.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=3, uniform="audit")
        body.grid_columnconfigure(1, weight=2, uniform="audit")

        self._build_attestation_card(body)
        self._build_run_card(body)

    def _build_target_card(self) -> None:
        card = Card(self, padding=16, fonts=self.fonts)
        card.grid(row=0, column=0, sticky="ew")
        card.body.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            card.body,
            text="Target network",
            font=self.fonts.small_bold,
            text_color=theme.MUTED,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=(0, 10))

        self.target_var = ctk.StringVar(value=_MANUAL)
        self.target_menu = ctk.CTkOptionMenu(
            card.body,
            values=[_MANUAL],
            variable=self.target_var,
            command=lambda _value: self._on_target_selected(),
            width=460,
            height=32,
            corner_radius=8,
            font=self.fonts.small,
            dropdown_font=self.fonts.small,
            fg_color=theme.RAISED,
            button_color=theme.BORDER,
            button_hover_color=theme.HOVER,
            text_color=theme.TEXT,
        )
        self.target_menu.grid(row=0, column=1, sticky="w")
        self.scan_button = ctk.CTkButton(
            card.body,
            text="Scan now",
            command=self._scan,
            width=92,
            height=32,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        )
        self.scan_button.grid(row=0, column=2, padx=(10, 0), sticky="e")

        self.target_detail = ctk.CTkLabel(
            card.body,
            text="Choose a scanned network or enter target details manually.",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self.target_detail.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 0))

        self.manual_frame = ctk.CTkFrame(card.body, fg_color=theme.TRANSPARENT)
        self.manual_frame.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.manual_frame.grid_columnconfigure(3, weight=1)
        ctk.CTkLabel(
            self.manual_frame,
            text="SSID",
            font=self.fonts.small,
            text_color=theme.MUTED,
        ).grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.manual_ssid_var = ctk.StringVar(value="")
        ctk.CTkEntry(
            self.manual_frame,
            textvariable=self.manual_ssid_var,
            placeholder_text="Exact network name",
            width=220,
            height=30,
            corner_radius=8,
            font=self.fonts.small,
            fg_color=theme.RAISED,
            border_color=theme.BORDER,
            text_color=theme.TEXT,
        ).grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(
            self.manual_frame,
            text="BSSID",
            font=self.fonts.small,
            text_color=theme.MUTED,
        ).grid(row=0, column=2, sticky="w", padx=(16, 6))
        self.manual_bssid_var = ctk.StringVar(value="")
        ctk.CTkEntry(
            self.manual_frame,
            textvariable=self.manual_bssid_var,
            placeholder_text="AA:BB:CC:DD:EE:FF (optional)",
            width=210,
            height=30,
            corner_radius=8,
            font=self.fonts.small,
            fg_color=theme.RAISED,
            border_color=theme.BORDER,
            text_color=theme.TEXT,
        ).grid(row=0, column=3, sticky="w")
        for variable in (self.manual_ssid_var, self.manual_bssid_var):
            variable.trace_add("write", lambda *_a: self._on_manual_changed())

        mode_row = ctk.CTkFrame(card.body, fg_color=theme.TRANSPARENT)
        mode_row.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        mode_row.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(
            mode_row,
            text="Mode",
            font=self.fonts.small,
            text_color=theme.MUTED,
        ).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.mode_var = ctk.StringVar(value="Offline policy")
        self.mode_tabs = ctk.CTkSegmentedButton(
            mode_row,
            values=["Offline policy", "Live check"],
            variable=self.mode_var,
            command=lambda _value: self._apply_mode(),
            font=self.fonts.small_bold,
            height=30,
            corner_radius=8,
            fg_color=theme.RAISED,
            selected_color=theme.ACCENT,
            selected_hover_color=theme.ACCENT_HOVER,
            unselected_color=theme.RAISED,
            unselected_hover_color=theme.HOVER,
            text_color=theme.TEXT,
        )
        self.mode_tabs.grid(row=0, column=1, sticky="w")
        self.mode_note = ctk.CTkLabel(
            mode_row,
            text="",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="e",
            justify="right",
            wraplength=560,
        )
        self.mode_note.grid(row=0, column=2, sticky="e", padx=(12, 0))

    def _build_attestation_card(self, parent) -> None:
        card = Card(
            parent,
            title="Attestation and scope",
            subtitle="The audit refuses to run without these confirmations.",
            padding=16,
            fonts=self.fonts,
        )
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        card.body.grid_rowconfigure(0, weight=1)
        card.body.grid_columnconfigure(0, weight=1)

        scroll = ctk.CTkScrollableFrame(
            card.body,
            fg_color=theme.TRANSPARENT,
            corner_radius=0,
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.HOVER,
        )
        scroll.grid(row=0, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            scroll,
            text="Type the exact SSID to confirm the target",
            font=self.fonts.small_bold,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.typed_ssid_var = ctk.StringVar(value="")
        self.typed_entry = ctk.CTkEntry(
            scroll,
            textvariable=self.typed_ssid_var,
            placeholder_text="Case-sensitive SSID",
            height=34,
            corner_radius=8,
            font=self.fonts.body,
            fg_color=theme.RAISED,
            border_color=theme.BORDER,
            text_color=theme.TEXT,
        )
        self.typed_entry.grid(row=1, column=0, sticky="ew", pady=(6, 4))
        self.typed_entry.bind("<KeyRelease>", lambda _e: self._invalidate_token())
        ctk.CTkLabel(
            scroll,
            text="Spaces and capitalisation must match exactly.",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
        ).grid(row=2, column=0, sticky="w")

        self.owner_var = ctk.BooleanVar(value=False)
        self.scope_var = ctk.BooleanVar(value=False)
        self.live_ack_var = ctk.BooleanVar(value=False)
        self.owner_check = self._attestation_check(
            scroll,
            "I own this network, or I have explicit permission to test it.",
            self.owner_var,
            row=3,
            pady=(14, 6),
        )
        self.scope_check = self._attestation_check(
            scroll,
            "I understand the scope: one candidate per authorization, no looping or "
            "automated retries.",
            self.scope_var,
            row=4,
        )
        self.live_ack_check = self._attestation_check(
            scroll,
            "I understand a live check briefly drops my current Wi-Fi connection and "
            "creates a temporary profile that is removed afterwards.",
            self.live_ack_var,
            row=5,
        )

        self.live_section = ctk.CTkFrame(scroll, fg_color=theme.TRANSPARENT)
        self.live_section.grid(row=6, column=0, sticky="ew", pady=(14, 0))
        self.live_section.grid_columnconfigure(0, weight=1)
        ctk.CTkFrame(self.live_section, height=1, fg_color=theme.BORDER).grid(
            row=0, column=0, sticky="ew", pady=(0, 12)
        )
        ctk.CTkLabel(
            self.live_section,
            text="Live single-candidate check",
            font=self.fonts.small_bold,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=1, column=0, sticky="w")
        ctk.CTkLabel(
            self.live_section,
            text="Enter exactly one passphrase. It is held only in memory and never logged.",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=440,
        ).grid(row=2, column=0, sticky="w", pady=(2, 6))

        candidate_row = ctk.CTkFrame(self.live_section, fg_color=theme.TRANSPARENT)
        candidate_row.grid(row=3, column=0, sticky="ew")
        candidate_row.grid_columnconfigure(0, weight=1)
        self.candidate_var = ctk.StringVar(value="")
        self.candidate_entry = ctk.CTkEntry(
            candidate_row,
            textvariable=self.candidate_var,
            placeholder_text="One candidate passphrase",
            show="•",
            height=34,
            corner_radius=8,
            font=self.fonts.body,
            fg_color=theme.RAISED,
            border_color=theme.BORDER,
            text_color=theme.TEXT,
        )
        self.candidate_entry.grid(row=0, column=0, sticky="ew")
        self.show_candidate_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            candidate_row,
            text="Show",
            variable=self.show_candidate_var,
            command=self._toggle_candidate_visibility,
            font=self.fonts.small,
            text_color=theme.MUTED,
            checkbox_width=16,
            checkbox_height=16,
            corner_radius=4,
            border_width=2,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            border_color=theme.BORDER,
            checkmark_color=theme.WHITE,
        ).grid(row=0, column=1, padx=(8, 0))

        self.auth_status = ctk.CTkLabel(
            self.live_section,
            text="Not authorized for a live check.",
            font=self.fonts.small,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=440,
        )
        self.auth_status.grid(row=4, column=0, sticky="w", pady=(8, 4))

        auth_buttons = ctk.CTkFrame(self.live_section, fg_color=theme.TRANSPARENT)
        auth_buttons.grid(row=5, column=0, sticky="w")
        self.authorize_button = ctk.CTkButton(
            auth_buttons,
            text="Authorize one check",
            command=self.authorize_live,
            width=150,
            height=32,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        )
        self.authorize_button.grid(row=0, column=0, padx=(0, 8))
        self.verify_button = ctk.CTkButton(
            auth_buttons,
            text="Verify candidate once",
            command=self.verify_live,
            width=164,
            height=32,
            corner_radius=8,
            fg_color=theme.DANGER,
            hover_color=theme.DANGER_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
            state="disabled",
        )
        self.verify_button.grid(row=0, column=1)

        self.limits_label = ctk.CTkLabel(
            self.live_section,
            text="",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            wraplength=440,
        )
        self.limits_label.grid(row=6, column=0, sticky="w", pady=(8, 0))
        self._update_limits()

        self.offline_note = ctk.CTkLabel(
            scroll,
            text=(
                "Offline policy analysis reads candidate strings only. It has no backend, "
                "opens no connection and changes nothing on this machine."
            ),
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=440,
        )
        self.offline_note.grid(row=7, column=0, sticky="w", pady=(14, 0))

    def _build_run_card(self, parent) -> None:
        card = Card(
            parent,
            title="Candidate source and run",
            subtitle="Nothing runs until the attestation above is complete.",
            padding=16,
            fonts=self.fonts,
        )
        card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        card.body.grid_columnconfigure(0, weight=1)
        card.body.grid_rowconfigure(4, weight=1)

        self.offline_frame = ctk.CTkFrame(card.body, fg_color=theme.TRANSPARENT)
        self.offline_frame.grid(row=0, column=0, sticky="ew")
        self.offline_frame.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            self.offline_frame,
            text="Offline candidates",
            font=self.fonts.small_bold,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.source_var = ctk.StringVar(value=_GENERATOR_SOURCE)
        ctk.CTkOptionMenu(
            self.offline_frame,
            values=[_GENERATOR_SOURCE, _DICTIONARY_SOURCE],
            variable=self.source_var,
            command=lambda _value: self._on_source_changed(),
            width=160,
            height=30,
            corner_radius=8,
            font=self.fonts.small,
            dropdown_font=self.fonts.small,
            fg_color=theme.RAISED,
            button_color=theme.BORDER,
            button_hover_color=theme.HOVER,
            text_color=theme.TEXT,
        ).grid(row=0, column=1, sticky="e")
        self.source_info = ctk.CTkLabel(
            self.offline_frame,
            text="",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=380,
        )
        self.source_info.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 4))
        self.choose_source_button = ctk.CTkButton(
            self.offline_frame,
            text="Choose dictionary…",
            command=self._choose_dictionary,
            width=150,
            height=30,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        )
        self.choose_source_button.grid(row=2, column=0, sticky="w", pady=(4, 0))
        self.choose_source_button.grid_remove()

        self.live_note = ctk.CTkLabel(
            card.body,
            text=(
                "Live mode uses the single candidate in the attestation panel. The app creates "
                "a uniquely named temporary profile, tries exactly once, observes the result "
                "and removes the profile in a finally block."
            ),
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=380,
        )
        self.live_note.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        self.live_note.grid_remove()

        action_row = ctk.CTkFrame(card.body, fg_color=theme.TRANSPARENT)
        action_row.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        action_row.grid_columnconfigure(0, weight=1)
        self.run_button = ctk.CTkButton(
            action_row,
            text="Run offline audit",
            command=self.run_offline,
            width=170,
            height=34,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.button,
        )
        self.run_button.grid(row=0, column=0, sticky="w")

        self.progress = ProgressRow(
            card.body,
            fonts=self.fonts,
            on_cancel=self._cancel_current,
        )
        self.progress.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        self.progress.grid_remove()

        self.result_card = Card(
            card.body,
            title="Result summary",
            padding=12,
            fonts=self.fonts,
        )
        self.result_card.grid(row=4, column=0, sticky="nsew", pady=(12, 0))
        self.result_card.body.grid_columnconfigure(0, weight=1)
        self.result_card.body.grid_rowconfigure(0, weight=1)
        self.result_body = ctk.CTkFrame(
            self.result_card.body, fg_color=theme.TRANSPARENT
        )
        self.result_body.grid(row=0, column=0, sticky="nsew")
        self.result_body.grid_columnconfigure(0, weight=1)
        self._render_placeholder()

    # ------------------------------------------------------------------ helpers
    def _attestation_check(
        self, parent, text: str, variable, *, row: int, pady=(0, 6)
    ) -> ctk.CTkCheckBox:
        checkbox = ctk.CTkCheckBox(
            parent,
            text=textwrap.fill(text, 64),
            variable=variable,
            command=self._on_attestation_changed,
            font=self.fonts.small,
            text_color=theme.TEXT,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            border_width=2,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            border_color=theme.BORDER,
            checkmark_color=theme.WHITE,
        )
        checkbox.grid(row=row, column=0, sticky="w", pady=pady)
        return checkbox

    def _toggle_candidate_visibility(self) -> None:
        self.candidate_entry.configure(show="" if self.show_candidate_var.get() else "•")

    def _cancel_current(self) -> None:
        for key in (_SCAN_KEY, _OFFLINE_KEY, _LIVE_KEY):
            self.app.cancel_task(key)

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.run_button.configure(state=state)
        self.authorize_button.configure(state=state)
        self.scan_button.configure(state=state)
        if busy:
            self.verify_button.configure(state="disabled")
        else:
            self._refresh_live_buttons()
        if message:
            self.app.set_page_subtitle(message)

    def _refresh_live_buttons(self) -> None:
        live = self._mode_is_live()
        authorized = self._token is not None
        self.verify_button.configure(
            state="normal" if (live and authorized and not self._busy) else "disabled"
        )
        self.authorize_button.configure(
            state="normal" if (live and not self._busy) else "disabled"
        )

    def _mode_is_live(self) -> bool:
        try:
            return self.mode_var.get() == "Live check"
        except Exception:
            return False

    # ------------------------------------------------------------------ scan
    def on_show(self) -> None:
        self.app.set_page_subtitle(self.subtitle)
        if not self._state_listening:
            self.app.app_state.add_listener(self._on_state)
            self._state_listening = True
        scan = self.app.app_state.snapshot().scan or self.app.services.scan.last_result
        if scan is not None and scan is not self._last_scan_ref:
            self._populate_from_scan(scan)
        self._refresh_source_info()
        self._update_limits()
        if not self._networks and not self._scan_requested:
            self._scan_requested = True
            self._scan()

    def on_hide(self) -> None:
        """Drop the candidate and any unused token when the page is left."""
        if self._state_listening:
            self.app.app_state.remove_listener(self._on_state)
            self._state_listening = False
        self._close_results_dialog()
        self._invalidate_token()
        self.candidate_var.set("")
        self.show_candidate_var.set(False)
        self.candidate_entry.configure(show="•")
        if hasattr(self, "_verified_label"):
            self._verified_label.configure(
                text="••••••••", text_color=theme.MUTED
            )
            self._verified_revealed = False

    def _on_state(self, snapshot: StateSnapshot) -> None:
        if snapshot.scan is not None and snapshot.scan is not self._last_scan_ref:
            self._populate_from_scan(snapshot.scan)

    def _scan(self) -> None:
        if self._busy:
            return
        if self.app.tasks.is_running(_SCAN_KEY):
            return
        self.scan_button.configure(state="disabled")
        self._set_busy(True, "Scanning for target networks…")
        self.progress.begin(
            "Scanning nearby networks…",
            indeterminate=True,
            on_cancel=lambda: self.app.cancel_task(_SCAN_KEY),
        )

        def worker(context):
            return self.app.services.scan.scan(context, force=True)

        if not self.app.start_task(_SCAN_KEY, worker):
            self._set_busy(False)

    def _populate_from_scan(self, result: ScanResult | None) -> None:
        if result is None:
            return
        self._last_scan_ref = result
        previous_target = self._targets.get(self.target_var.get())
        self._networks = list(result.networks)
        self._targets.clear()
        labels: list[str] = []
        for network in self._networks:
            base = (
                f"{network.display_ssid} · {network.signal_percent}% · "
                f"{network.security_label} · {network.bssid or 'no BSSID'}"
            )
            label = base
            suffix = 2
            while label in self._targets:
                label = f"{base} #{suffix}"
                suffix += 1
            self._targets[label] = network
            labels.append(label)
        labels.append(_MANUAL)
        self.target_menu.configure(values=labels)
        current = self.target_var.get()
        if self._pending_target_key:
            pending_label = next(
                (
                    lbl
                    for lbl, net in self._targets.items()
                    if net.key == self._pending_target_key
                ),
                None,
            )
            if pending_label is not None:
                current = pending_label
                self.target_var.set(current)
                self._pending_target_key = ""
        if current not in labels and previous_target is not None:
            matched_label = next(
                (
                    lbl
                    for lbl, net in self._targets.items()
                    if net.key == previous_target.key
                ),
                None,
            )
            if matched_label is not None:
                current = matched_label
                self.target_var.set(current)
        if current not in labels:
            self.target_var.set(labels[0])
        self._on_target_selected()

    def _on_target_selected(self) -> None:
        value = self.target_var.get()
        network = self._targets.get(value)
        self._invalidate_token()
        self.typed_ssid_var.set("")
        if network is None:
            self.manual_frame.grid()
            self.target_detail.configure(
                text="Manual target: enter the exact SSID and, if known, the BSSID."
            )
        else:
            self.manual_frame.grid_remove()
            self.target_detail.configure(
                text=(
                    f"{network.display_ssid} · BSSID {network.bssid or 'unknown'} · "
                    f"{network.signal_percent}% ({signal_label(network.signal_percent)}) · "
                    f"{network.security_label} · channel {network.channel or '—'} · "
                    f"{network.band.value}"
                )
            )

    def _on_manual_changed(self) -> None:
        if self.target_var.get() == _MANUAL:
            self._invalidate_token()
        self._refresh_source_info()

    def _on_attestation_changed(self) -> None:
        self._invalidate_token()
        self._refresh_source_info()

    def _apply_mode(self) -> None:
        live = self._mode_is_live()
        if live:
            self.offline_frame.grid_remove()
            self.live_note.grid()
            self.run_button.grid_remove()
            self.live_section.grid()
            self.offline_note.grid_remove()
            self.mode_note.configure(
                text=(
                    "One candidate, one token, one attempt. A live check can briefly drop "
                    "your current Wi-Fi connection."
                ),
                text_color=theme.WARN,
            )
        else:
            self.offline_frame.grid()
            self.live_note.grid_remove()
            self.run_button.grid()
            self.live_section.grid_remove()
            self.offline_note.grid()
            self.mode_note.configure(
                text="No network contact: candidates are scored locally.",
                text_color=theme.FAINT,
            )
        self._invalidate_token()
        self._refresh_live_buttons()
        self._refresh_source_info()

    # ------------------------------------------------------------------ target
    def _target_values(self) -> tuple[str, str] | None:
        if self.target_var.get() == _MANUAL:
            ssid = self.manual_ssid_var.get().strip()
            bssid = self.manual_bssid_var.get().strip()
        else:
            if not self._targets and self._last_scan_ref is None:
                self._status("Scan for networks first, then select an audit target.", error=True)
                return None
            network = self._targets.get(self.target_var.get())
            if network is None:
                self._status("Select a scanned network target, or switch to Manual entry.", error=True)
                return None
            ssid = network.ssid
            bssid = network.bssid
        try:
            clean_ssid = validate_ssid(ssid)
            clean_bssid = validate_bssid(bssid) if bssid else ""
        except ValidationError as exc:
            self._report_local_error(str(exc))
            return None
        return clean_ssid, clean_bssid

    def _attestation_complete(self, *, live: bool) -> bool:
        target = self._target_values()
        if target is None:
            return False
        ssid, _bssid = target
        typed = self.typed_ssid_var.get()
        if typed != ssid:
            self._report_local_error(
                "Type the exact target SSID to confirm scope before running."
            )
            return False
        if not self.owner_var.get():
            self._report_local_error(
                "Confirm that this is your network or that you have explicit permission."
            )
            return False
        if not self.scope_var.get():
            self._report_local_error(
                "Confirm the single-shot scope before running the audit."
            )
            return False
        if live and not self.live_ack_var.get():
            self._report_local_error(
                "Acknowledge that a live check can briefly drop your current Wi-Fi connection."
            )
            return False
        return True

    def _report_local_error(self, message: str) -> None:
        self.app.toast_message(message, kind="warning")
        self._status(message, error=True)

    def _status(self, message: str, *, error: bool = False, success: bool = False) -> None:
        if not hasattr(self, "result_body"):
            return
        self._clear_result()
        color = theme.DANGER if error else (theme.SUCCESS if success else theme.MUTED)
        ctk.CTkLabel(
            self.result_body,
            text=message,
            font=self.fonts.small,
            text_color=color,
            anchor="w",
            justify="left",
            wraplength=380,
        ).grid(row=0, column=0, sticky="w")

    # ------------------------------------------------------------------ offline
    def _on_source_changed(self) -> None:
        self._refresh_source_info()

    def _refresh_source_info(self) -> None:
        if not hasattr(self, "source_info"):
            return
        source = self.source_var.get()
        if source == _DICTIONARY_SOURCE:
            self.choose_source_button.grid()
            if self._source_path is None:
                self.source_info.configure(
                    text="Choose a .txt/.lst/.dict file up to 200 MB. Entries are validated "
                    "and scored one line at a time."
                )
            else:
                size = self._source_path.stat().st_size if self._source_path.exists() else 0
                self.source_info.configure(
                    text=f"{self._source_path} · {size / 1024:.0f} KB"
                )
            return
        self.choose_source_button.grid_remove()
        settings = self.app.services.generator
        try:
            settings.validated()
            count = settings.estimate(cap=settings.max_candidates)
            span = (
                str(settings.lengths().start)
                if settings.lengths().start == settings.lengths().stop - 1
                else f"{settings.lengths().start}–{settings.lengths().stop - 1}"
            )
            text = (
                f"Uses the generator settings: {len(settings.characters())} characters · "
                f"length {span} · up to {min(count, settings.max_candidates):,} candidates."
            )
            if count > settings.max_candidates:
                text += " The generator cap will stop the audit early."
        except Exception as exc:
            text = f"Generator settings are invalid: {exc}"
        self.source_info.configure(text=text)

    def _choose_dictionary(self) -> None:
        choice = filedialog.askopenfilename(
            parent=self,
            title="Choose candidate list for offline audit",
            filetypes=[
                ("Dictionary files", "*.txt *.lst *.dict"),
                ("Text files", "*.txt"),
                ("All files", "*.*"),
            ],
        )
        if not choice:
            return
        try:
            path = validate_import_file(
                choice,
                max_bytes=MAX_DICTIONARY_BYTES,
                suffixes=(".txt", ".lst", ".dict"),
            )
        except ValidationError as exc:
            self.app.toast_message(str(exc), kind="warning")
            return
        self._source_path = path
        self._refresh_source_info()

    # ------------------------------------------------------------------ cross-view actions
    def select_network(self, network) -> None:
        """Pre-select a scanned network as the audit target."""
        if network is None:
            return
        self._pending_target_key = str(getattr(network, "key", "") or "")
        # Refresh targets from the latest scan so the label exists when possible.
        scan = self.app.app_state.snapshot().scan or self.app.services.scan.last_result
        if scan is not None and scan is not self._last_scan_ref:
            self._populate_from_scan(scan)
        self._apply_target_selection(network)

    def _apply_target_selection(self, network) -> bool:
        matched_label = next(
            (
                label
                for label, item in self._targets.items()
                if item.key == getattr(network, "key", None)
            ),
            None,
        )
        if matched_label is None:
            # Not in the current scan list; fall back to manual target entry.
            self.target_var.set(_MANUAL)
            self._on_target_selected()
            self.manual_ssid_var.set(getattr(network, "ssid", "") or "")
            self.manual_bssid_var.set(getattr(network, "bssid", "") or "")
        else:
            self.target_var.set(matched_label)
            self._on_target_selected()
        self._status(
            f"Target set to {getattr(network, 'display_ssid', 'the selected network')}. "
            "Complete the attestation before running the audit."
        )
        return matched_label is not None

    def use_dictionary(self, path: Path) -> None:
        """Use a dictionary file as the offline audit source."""
        try:
            resolved = validate_import_file(
                path,
                max_bytes=MAX_DICTIONARY_BYTES,
                suffixes=(".txt", ".lst", ".dict"),
            )
        except ValidationError as exc:
            self.app.toast_message(str(exc), kind="warning")
            return
        self._source_path = resolved
        self.source_var.set(_DICTIONARY_SOURCE)
        self._apply_mode()
        self._refresh_source_info()
        self._status(f"Dictionary source set: {resolved.name}")

    def use_generator(self) -> None:
        """Use the current generator settings as the offline audit source."""
        self.source_var.set(_GENERATOR_SOURCE)
        self._apply_mode()
        self._refresh_source_info()
        self._status("Generator settings selected as the audit source.")

    def _offline_candidates(self, context):
        limit = max(1, int(self.app.settings.max_generator_candidates))
        if self.source_var.get() == _DICTIONARY_SOURCE:
            if self._source_path is None:
                raise ValidationError("Choose a dictionary file first.")
            path = validate_import_file(
                self._source_path,
                max_bytes=MAX_DICTIONARY_BYTES,
                suffixes=(".txt", ".lst", ".dict"),
            )

            def reader():
                with path.open("r", encoding="utf-8", errors="replace", newline=None) as handle:
                    for line in handle:
                        yield line.strip()

            return islice(reader(), limit)
        settings = self.app.services.generator
        settings.validated()
        return islice(settings.iter_candidates(context), limit)

    def run_offline(self) -> None:
        if self._busy:
            return
        target = self._target_values()
        if target is None:
            return
        if not self._attestation_complete(live=False):
            return
        ssid, bssid = target
        self._set_busy(True, "Analyzing candidates offline…")
        self.progress.begin(
            "Analyzing candidates offline…",
            indeterminate=True,
            on_cancel=lambda: self.app.cancel_task(_OFFLINE_KEY),
        )
        self._status("Scoring candidates locally. No network connection will be attempted.")

        def worker(context):
            source = self._offline_candidates(context)
            return self.app.services.auditor.audit(
                source,
                target_ssid=ssid,
                target_bssid=bssid,
                context=context,
            )

        if not self.app.start_task(_OFFLINE_KEY, worker):
            self._set_busy(False)

    # ------------------------------------------------------------------ live
    def _invalidate_token(self) -> None:
        token = getattr(self, "_token", None)
        if token is not None:
            try:
                self.app.services.authorization.revoke(token.value)
            except Exception:
                pass
        self._token = None
        if hasattr(self, "auth_status"):
            self.auth_status.configure(
                text="Not authorized for a live check.", text_color=theme.MUTED
            )
        if hasattr(self, "verify_button"):
            self._refresh_live_buttons()

    def _update_limits(self) -> None:
        if not hasattr(self, "limits_label"):
            return
        remaining = self.app.services.authorization.remaining_attempts()
        cooldown = self.app.services.authorization.cooldown_remaining()
        text = (
            f"{remaining} of {LIVE_ATTEMPT_BUDGET} attempts left in this 10-minute window. "
            "Tokens expire after 30 minutes and can be used once."
        )
        if cooldown > 0:
            text += f" Cooldown: {int(cooldown) + 1}s."
        self.limits_label.configure(text=text)

    def authorize_live(self) -> None:
        if self._busy:
            return
        target = self._target_values()
        if target is None:
            return
        ssid, bssid = target
        if not self._attestation_complete(live=True):
            return
        try:
            token = self.app.services.authorization.authorize(
                ssid,
                typed_ssid=self.typed_ssid_var.get(),
                bssid=bssid,
                owner_attested=self.owner_var.get(),
                scope_confirmed=self.scope_var.get(),
            )
        except AuthorizationError as exc:
            self._status(str(exc), error=True)
            self.app.logger.warning("AUDIT", "Live authorization refused.", detail=exc.code)
            return
        self._token = token
        expires = token.expires_at.strftime("%H:%M:%S")
        self.auth_status.configure(
            text=(
                f"Authorized for '{token.ssid}' until {expires}. Single use; verify exactly "
                "one candidate."
            ),
            text_color=theme.SUCCESS,
        )
        self.app.logger.log(
            "AUDIT", "Live authorization issued (single use).", status="success"
        )
        self._update_limits()
        self._refresh_live_buttons()

    def verify_live(self) -> None:
        if self._busy:
            return
        if self._token is None:
            self._status("Authorize a single live check first.", error=True)
            return
        candidate = self.candidate_var.get()
        try:
            validate_wpa_key(candidate)
        except ValidationError as exc:
            self._status(f"The candidate is not a valid WPA passphrase: {exc}", error=True)
            return
        token = self._token
        self._token = None
        self._set_busy(True, "Running one gated live check…")
        self.progress.begin(
            "Checking one candidate; a temporary profile will be removed afterwards…",
            indeterminate=True,
            on_cancel=lambda: self.app.cancel_task(_LIVE_KEY),
        )
        self._status(
            "One candidate is being checked. Do not close the app; cleanup runs in a "
            "finally block."
        )
        self.auth_status.configure(
            text="Token spent. Cleanup will remove the temporary profile.",
            text_color=theme.WARN,
        )

        def worker(context):
            return self.app.services.verifier.verify(token, candidate, context=context)

        if not self.app.start_task(_LIVE_KEY, worker):
            self._set_busy(False)

    # ------------------------------------------------------------------ events
    def handle_task_event(self, event: TaskEvent) -> None:
        if event.key == _SCAN_KEY:
            self._handle_scan_event(event)
        elif event.key == _OFFLINE_KEY:
            self._handle_report_event(event)
        elif event.key == _LIVE_KEY:
            self._handle_report_event(event)

    def _handle_scan_event(self, event: TaskEvent) -> None:
        if event.kind == KIND_RESULT:
            self._set_busy(False)
            self.progress.finish("Network scan complete.")
            self.after(1400, self.progress.hide)
            result = event.payload
            if isinstance(result, ScanResult):
                self._populate_from_scan(result)
                self.app.app_state.set_scan(result)
                self.app.set_last_scan(result.scanned_at or "No scan yet")
                self.app.logger.log(
                    "AUDIT",
                    f"Audit target scan found {len(result.networks):,} network(s).",
                    status="info",
                )
        elif event.kind == KIND_ERROR:
            self._set_busy(False)
            self.progress.fail(f"Scan failed: {event.error}")
            self.after(1600, self.progress.hide)
            self._status(f"Scan failed: {event.error}", error=True)
            self.app.logger.error("AUDIT", "Audit target scan failed.", detail=event.error)
        elif event.kind == KIND_CANCELLED:
            self._set_busy(False)
            self.progress.finish("Scan cancelled.", kind="info")
            self.after(1000, self.progress.hide)

    def _handle_report_event(self, event: TaskEvent) -> None:
        live = event.key == _LIVE_KEY
        if event.kind == KIND_PROGRESS:
            self.progress.update(event.message or "Working…")
            return
        if event.kind == KIND_RESULT:
            report = event.payload
            self._set_busy(False)
            self._update_limits()
            if not isinstance(report, AuditReport):
                self.progress.fail("The audit service returned an unexpected result.")
                self._status("The audit service returned an unexpected result.", error=True)
                return
            self._last_report = report
            self._render_report(report)
            summary = (
                f"{report.status.value} · {report.candidates_analyzed:,} analyzed · "
                f"{report.weak_candidates:,} weak"
            )
            self.progress.finish(summary)
            self.after(2200, self.progress.hide)
            if live:
                self.candidate_var.set("")
                self.auth_status.configure(
                    text="The live token was consumed. Authorize again for another check.",
                    text_color=theme.MUTED,
                )
                self._refresh_live_buttons()
            self.app.logger.log(
                "AUDIT",
                f"{'Live' if live else 'Offline'} audit {report.status.value} · "
                f"{report.candidates_analyzed:,} candidate(s).",
                status="success" if report.status in (
                    AuditStatus.COMPLETED,
                    AuditStatus.VERIFIED,
                ) else "warning",
            )
            for warning in report.warnings:
                self.app.logger.warning("AUDIT", "Audit cleanup warning.", detail=warning)
        elif event.kind == KIND_ERROR:
            self._set_busy(False)
            self._update_limits()
            self.progress.fail(f"Audit failed: {event.error}")
            self._status(f"Audit failed: {event.error}", error=True)
            self.app.logger.error("AUDIT", "Audit failed.", detail=event.error)
            if live:
                self.auth_status.configure(
                    text="The live check failed. Authorize again before retrying.",
                    text_color=theme.DANGER,
                )
                self._refresh_live_buttons()
        elif event.kind == KIND_CANCELLED:
            self._set_busy(False)
            self._update_limits()
            self.progress.finish("Audit cancelled.", kind="info")
            self.after(1200, self.progress.hide)
            if live:
                self.auth_status.configure(
                    text="Cancelled. Cleanup ran; authorize again for another check.",
                    text_color=theme.MUTED,
                )
                self._refresh_live_buttons()

    # ------------------------------------------------------------------ report
    def _clear_result(self) -> None:
        for child in self.result_body.winfo_children():
            child.destroy()

    def _render_placeholder(self) -> None:
        self._clear_result()
        ctk.CTkLabel(
            self.result_body,
            text="No audit has run yet. Complete the attestation, then run offline analysis "
            "or a gated live check.",
            font=self.fonts.small,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=380,
        ).grid(row=0, column=0, sticky="w")

    def _render_report(self, report: AuditReport) -> None:
        self._clear_result()
        row = 0
        header = ctk.CTkFrame(self.result_body, fg_color=theme.TRANSPARENT)
        header.grid(row=row, column=0, sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text=report.target_ssid or "Target",
            font=self.fonts.small_bold,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        Badge(
            header,
            text=report.status.value.replace("_", " ").title(),
            kind=_STATUS_KIND.get(report.status, "neutral"),
            dot=True,
            fonts=self.fonts,
        ).grid(row=0, column=1, sticky="e")
        row += 1

        ctk.CTkLabel(
            self.result_body,
            text=(
                f"{report.audit_type.value.title()} · {report.duration_label} · "
                f"{report.candidates_analyzed:,} analyzed · {report.valid_candidates:,} valid · "
                f"{report.weak_candidates:,} weak · {report.invalid_candidates:,} invalid"
            ),
            font=self.fonts.tiny,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=380,
        ).grid(row=row, column=0, sticky="w", pady=(6, 0))
        row += 1

        ctk.CTkLabel(
            self.result_body,
            text=report.message or "Completed.",
            font=self.fonts.small,
            text_color=theme.TEXT,
            anchor="w",
            justify="left",
            wraplength=380,
        ).grid(row=row, column=0, sticky="w", pady=(8, 0))
        row += 1

        if report.recommendations:
            tips = "\n".join(f"• {tip}" for tip in report.recommendations[:3])
            ctk.CTkLabel(
                self.result_body,
                text=tips,
                font=self.fonts.tiny,
                text_color=theme.MUTED,
                anchor="w",
                justify="left",
                wraplength=380,
            ).grid(row=row, column=0, sticky="w", pady=(8, 0))
            row += 1

        if report.warnings:
            ctk.CTkLabel(
                self.result_body,
                text="Cleanup warnings: " + "; ".join(report.warnings[:2]),
                font=self.fonts.tiny,
                text_color=theme.WARN,
                anchor="w",
                justify="left",
                wraplength=380,
            ).grid(row=row, column=0, sticky="w", pady=(8, 0))
            row += 1

        if report.verified_password is not None:
            self._build_verified_row(row, report)
            row += 1

        actions = ctk.CTkFrame(self.result_body, fg_color=theme.TRANSPARENT)
        actions.grid(row=row, column=0, sticky="ew", pady=(10, 0))
        actions.grid_columnconfigure(0, weight=1)
        ctk.CTkButton(
            actions,
            text="Open full report",
            command=self.open_results_dialog,
            width=142,
            height=30,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        ).grid(row=0, column=1, sticky="e")

    # ------------------------------------------------------------------ dialog
    def open_results_dialog(self) -> None:
        report = self._last_report
        if report is None:
            self.app.toast_message("Run an audit first to open a report.", kind="warning")
            return
        existing = self._results_dialog
        if existing is not None:
            try:
                if existing.winfo_exists():
                    existing.lift()
                    existing.focus_force()
                    return
            except Exception:
                pass
            self._results_dialog = None
        self._results_dialog = AuditResultsDialog(
            self,
            self.app,
            report,
            on_close=self._dialog_closed,
        )

    def _dialog_closed(self) -> None:
        self._results_dialog = None

    def _close_results_dialog(self) -> None:
        dialog = self._results_dialog
        if dialog is None:
            return
        try:
            dialog.close()
        except Exception:
            self._results_dialog = None

    def _build_verified_row(self, row: int, report: AuditReport) -> None:
        box = ctk.CTkFrame(
            self.result_body,
            fg_color=theme.RAISED,
            corner_radius=8,
            border_width=1,
            border_color=theme.SUCCESS,
        )
        box.grid(row=row, column=0, sticky="ew", pady=(10, 0))
        box.grid_columnconfigure(0, weight=1)
        secret = report.verified_password
        ctk.CTkLabel(
            box,
            text="Verified passphrase",
            font=self.fonts.tiny_bold,
            text_color=theme.SUCCESS,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 0))
        self._verified_label = ctk.CTkLabel(
            box,
            text="••••••••",
            font=self.fonts.mono_small,
            text_color=theme.MUTED,
            anchor="w",
        )
        self._verified_label.grid(row=1, column=0, sticky="w", padx=10, pady=(2, 8))

        buttons = ctk.CTkFrame(box, fg_color=theme.TRANSPARENT)
        buttons.grid(row=0, column=1, rowspan=2, padx=8)
        self._verified_revealed = False
        ctk.CTkButton(
            buttons,
            text="Reveal",
            command=lambda: self._toggle_verified(report),
            width=72,
            height=28,
            corner_radius=7,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        ).grid(row=0, column=0, padx=(0, 6))
        ctk.CTkButton(
            buttons,
            text="Copy",
            command=lambda: self._copy_verified(report),
            width=64,
            height=28,
            corner_radius=7,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
        ).grid(row=0, column=1)

    def _toggle_verified(self, report: AuditReport) -> None:
        secret = report.verified_password
        if secret is None or not hasattr(self, "_verified_label"):
            return
        self._verified_revealed = not getattr(self, "_verified_revealed", False)
        self._verified_label.configure(
            text=secret.reveal() if self._verified_revealed else "••••••••",
            text_color=theme.CYAN if self._verified_revealed else theme.MUTED,
        )

    def _copy_verified(self, report: AuditReport) -> None:
        secret = report.verified_password
        if secret is None:
            return
        self.app.clipboard.copy(secret.reveal())
        self.app.logger.protect_secret(secret.reveal())
        seconds = self.app.clipboard.clear_after_seconds
        suffix = f" It will be cleared in {seconds}s." if seconds else ""
        self.app.toast_message(f"Verified passphrase copied.{suffix}")
        self.app.logger.log("AUDIT", "Verified passphrase copied.", status="success")
