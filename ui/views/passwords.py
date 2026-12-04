"""Saved Wi-Fi Passwords: on-demand key recovery with masking by default."""

from __future__ import annotations

import customtkinter as ctk

from core.app_state import StateSnapshot
from core.models import RecoveryResult, SavedProfile
from ui import theme
from ui.views.base import BaseView
from ui.widgets import Badge, Card, DataTable, ProgressRow, TableColumn
from utils.security import MASK, Secret
from utils.threading_utils import (
    KIND_CANCELLED,
    KIND_ERROR,
    KIND_RESULT,
    TaskEvent,
)

_LIST_KEY = "profiles:list"
_KEY_PREFIX = "recovery:"


class PasswordsView(BaseView):
    key = "passwords"
    title = "Saved Wi-Fi Passwords"
    subtitle = "Recover keys for Wi-Fi profiles saved on this Windows account."
    icon = theme.NAV_ICONS["passwords"]

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._profiles: list[SavedProfile] = []
        self._secrets: dict[str, Secret] = {}
        self._errors: dict[str, str] = {}
        self._revealed = False
        self._busy = False
        self._selected_name = ""
        self._selected: SavedProfile | None = None
        self._pending_action = ""
        self._list_loaded = False
        self._state_listening = False
        self._build()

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
            placeholder_text="Search saved profiles…",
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

        self.refresh_button = ctk.CTkButton(
            controls,
            text="Refresh list",
            command=self.refresh,
            font=self.fonts.button,
            height=34,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
        )
        self.refresh_button.grid(row=0, column=1, padx=(10, 0))

        ctk.CTkLabel(
            controls,
            text="Keys stay masked until revealed and are forgotten when you leave this page.",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
        ).grid(row=0, column=3, sticky="e")

        self.progress = ProgressRow(
            self, fonts=self.fonts, on_cancel=lambda: self.app.cancel_task(_LIST_KEY)
        )
        self.progress.grid(row=1, column=0, sticky="ew", pady=(12, 10))
        self.progress.grid_remove()

        body = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=3, uniform="pw")
        body.grid_columnconfigure(1, weight=2, uniform="pw")

        self.table_card = Card(
            body,
            title="Saved profiles",
            subtitle="Metadata only until you ask for one key.",
            padding=16,
            fonts=self.fonts,
        )
        self.table_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.table_card.body.grid_rowconfigure(0, weight=1)
        self.table = DataTable(
            self.table_card.body,
            [
                TableColumn("name", "Profile", 190),
                TableColumn("security", "Security", 132),
                TableColumn("encryption", "Encryption", 112),
                TableColumn("key", "Stored key", 104, anchor="center"),
                TableColumn("status", "Status", 86, anchor="center"),
            ],
            height=14,
            empty_text="Select Refresh list to enumerate saved Wi-Fi profiles.",
            fonts=self.fonts,
        )
        self.table.grid(row=0, column=0, sticky="nsew")
        self.table.on_select(self._on_select)
        self.table.tree.bind("<Double-1>", self._on_double_click)

        self.detail_card = Card(
            body,
            title="Profile key",
            subtitle="Fetched on demand from the Windows WLAN service.",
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
        self._render_detail()

    # ------------------------------------------------------------------ lifecycle
    def on_show(self) -> None:
        self.app.set_page_subtitle(self.subtitle)
        if not self._state_listening:
            self.app.app_state.add_listener(self._on_state)
            self._state_listening = True
        snapshot = self.app.app_state.snapshot()
        if not self._list_loaded and snapshot.profiles_loaded:
            self._apply_profiles(list(snapshot.profiles))
        if not self._list_loaded:
            self.refresh()

    def on_hide(self) -> None:
        if self._state_listening:
            self.app.app_state.remove_listener(self._on_state)
            self._state_listening = False
        self._secrets.clear()
        self._revealed = False
        self._busy = False
        self._render_detail()

    def _on_state(self, snapshot: StateSnapshot) -> None:
        if snapshot.profiles_loaded and not self._busy:
            profiles = list(snapshot.profiles)
            if profiles != self._profiles or not self._list_loaded:
                self._apply_profiles(profiles)

    def _apply_profiles(self, profiles: list[SavedProfile]) -> None:
        self._profiles = profiles
        self._list_loaded = True
        self._apply_filter()
        if self._selected_name:
            self._selected = next(
                (p for p in self._profiles if p.name == self._selected_name), None
            )
            self._render_detail()

    def on_shortcut(self, action: str) -> bool:
        if action == "search":
            self.search.focus_set()
            return True
        if action == "refresh":
            self.refresh()
            return True
        if action == "escape":
            if str(self.search_var.get()):
                self.search_var.set("")
                return True
            return False
        return False

    # ------------------------------------------------------------------ list
    def refresh(self) -> None:
        self._secrets.clear()
        self._revealed = False
        self._errors.clear()

        def worker(context):
            context.progress("Reading saved profiles…")
            return self.app.services.profiles.list_profiles()

        if self.app.start_task(_LIST_KEY, worker):
            self._list_loaded = False
            self.refresh_button.configure(state="disabled")
            self.progress.begin("Reading saved Wi-Fi profiles…", indeterminate=True)

    def handle_task_event(self, event: TaskEvent) -> None:
        if event.key == _LIST_KEY:
            self._handle_list_event(event)
        elif event.key.startswith(_KEY_PREFIX):
            self._handle_recovery_event(event)

    def _handle_list_event(self, event: TaskEvent) -> None:
        if event.kind == KIND_RESULT:
            self.refresh_button.configure(state="normal")
            profiles = list(event.payload or [])
            self._apply_profiles(profiles)
            self.app.app_state.set_profiles(profiles)
            self.progress.finish(f"{len(self._profiles):,} saved profile(s).")
            self.after(1400, self.progress.hide)
            self.app.set_profile_count(len(self._profiles))
            self.app.logger.log(
                "PROFILES",
                f"Enumerated {len(self._profiles):,} saved profile(s).",
                status="success",
            )
        elif event.kind == KIND_ERROR:
            self.refresh_button.configure(state="normal")
            self._list_loaded = False
            self.progress.fail(f"Could not read profiles: {event.error}")
            self.app.toast_message(f"Could not read saved profiles: {event.error}", "error")
        elif event.kind == KIND_CANCELLED:
            self.refresh_button.configure(state="normal")
            self.progress.finish("Profile refresh cancelled.", kind="info")
            self.after(1000, self.progress.hide)

    def _apply_filter(self) -> None:
        needle = self.search_var.get().strip().casefold()
        rows = []
        for profile in self._profiles:
            haystack = f"{profile.name} {profile.security_label} {profile.encryption}".casefold()
            if needle and needle not in haystack:
                continue
            rows.append(
                {
                    "_iid": profile.name,
                    "_tag": "connected" if profile.is_connected else "",
                    "name": profile.name,
                    "security": profile.security_label,
                    "encryption": profile.encryption or "—",
                    "key": _key_status(profile),
                    "status": "Connected" if profile.is_connected else "",
                }
            )
        self.table.set_rows(rows)
        self.table.set_empty_text(
            "No saved Wi-Fi profiles match the filter."
            if self._profiles
            else "Select Refresh list to enumerate saved Wi-Fi profiles."
        )
        if self._selected_name and self.table.tree.exists(self._selected_name):
            self.table.tree.selection_set(self._selected_name)

    def _on_select(self, row: dict | None) -> None:
        if not row:
            self._selected = None
            self._selected_name = ""
        else:
            self._selected_name = str(row.get("_iid", ""))
            self._selected = next(
                (profile for profile in self._profiles if profile.name == self._selected_name),
                None,
            )
        self._revealed = False
        self._render_detail()

    def _on_double_click(self, _event=None) -> None:
        if self._selected is not None:
            self._request_key("reveal")

    # ------------------------------------------------------------------ detail
    def _render_detail(self) -> None:
        for child in self.detail_body.winfo_children():
            child.destroy()
        profile = self._selected
        if profile is None:
            ctk.CTkLabel(
                self.detail_body,
                text="Select a saved profile to fetch its key. Keys are never listed in bulk.",
                font=self.fonts.small,
                text_color=theme.MUTED,
                wraplength=300,
                justify="left",
            ).grid(row=0, column=0, sticky="w")
            return

        secret = self._secrets.get(profile.name)
        error = self._errors.get(profile.name)

        ctk.CTkLabel(
            self.detail_body,
            text=profile.name,
            font=self.fonts.h2,
            text_color=theme.TEXT,
            anchor="w",
            wraplength=320,
            justify="left",
        ).grid(row=0, column=0, sticky="w")
        badges = ctk.CTkFrame(self.detail_body, fg_color=theme.TRANSPARENT)
        badges.grid(row=1, column=0, sticky="w", pady=(6, 12))
        Badge(
            badges, text=profile.security_label, kind="neutral", fonts=self.fonts
        ).grid(row=0, column=0, padx=(0, 6))
        if profile.is_connected:
            Badge(badges, text="Connected", kind="success", dot=True, fonts=self.fonts).grid(
                row=0, column=1
            )

        for row, (label, value) in enumerate(
            (
                ("Encryption", profile.encryption or "—"),
                ("Stored key", _key_status(profile)),
                ("Profile type", "Saved on this PC"),
            ),
            start=2,
        ):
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
                font=self.fonts.small,
                text_color=theme.TEXT,
                anchor="w",
            ).grid(row=0, column=1, sticky="w")

        key_box = ctk.CTkFrame(
            self.detail_body,
            fg_color=theme.RAISED,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER,
        )
        key_box.grid(row=5, column=0, sticky="ew", pady=(14, 10))
        key_box.grid_columnconfigure(0, weight=1)
        if secret is None:
            shown = "Not loaded"
            color = theme.FAINT
        elif self._revealed:
            shown = secret.reveal()
            color = theme.CYAN
        else:
            shown = MASK
            color = theme.MUTED
        ctk.CTkLabel(
            key_box,
            text=shown,
            font=self.fonts.mono if secret is not None else self.fonts.small,
            text_color=color,
            anchor="w",
            wraplength=300,
            justify="left",
        ).grid(row=0, column=0, sticky="w", padx=14, pady=12)

        if error:
            ctk.CTkLabel(
                self.detail_body,
                text=error,
                font=self.fonts.small,
                text_color=theme.DANGER,
                wraplength=320,
                justify="left",
            ).grid(row=6, column=0, sticky="w", pady=(0, 8))

        buttons = ctk.CTkFrame(self.detail_body, fg_color=theme.TRANSPARENT)
        buttons.grid(row=7, column=0, sticky="w")
        reveal_text = "Hide" if (secret is not None and self._revealed) else (
            "Reveal key" if secret is None else "Reveal"
        )
        self.reveal_button = ctk.CTkButton(
            buttons,
            text=reveal_text,
            command=lambda: self._request_key("reveal"),
            width=104,
            height=32,
            corner_radius=7,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
            state="disabled" if self._busy else "normal",
        )
        self.reveal_button.grid(row=0, column=0, padx=(0, 6))
        self.copy_button = ctk.CTkButton(
            buttons,
            text="Copy key",
            command=lambda: self._request_key("copy"),
            width=104,
            height=32,
            corner_radius=7,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
            state="disabled" if self._busy else "normal",
        )
        self.copy_button.grid(row=0, column=1)

        self.key_status_label = ctk.CTkLabel(
            self.detail_body,
            text="Fetching the key…" if self._busy else "",
            font=self.fonts.small,
            text_color=theme.CYAN,
            anchor="w",
        )
        self.key_status_label.grid(row=8, column=0, sticky="w", pady=(8, 0))

        if not self._busy:
            ctk.CTkLabel(
                self.detail_body,
                text=(
                    "Windows stores this key for your signed-in account. It is not "
                    "written to WiFi Explorer's config or logs."
                ),
                font=self.fonts.tiny,
                text_color=theme.FAINT,
                wraplength=320,
                justify="left",
            ).grid(row=9, column=0, sticky="w", pady=(10, 0))

    # ------------------------------------------------------------------ recovery
    def _request_key(self, action: str) -> None:
        if self._selected is None:
            return
        profile = self._selected
        secret = self._secrets.get(profile.name)
        if secret is not None:
            if action == "copy":
                self._copy_secret(profile.name, secret)
            else:
                self._revealed = not self._revealed
                self._render_detail()
            return
        if self._busy:
            return

        self._busy = True
        self._pending_action = action
        self._render_detail()
        key = f"{_KEY_PREFIX}{profile.name}"

        def worker(context):
            context.progress(f"Fetching the key for {profile.name}…")
            return self.app.services.recovery.recover(profile.name)

        if not self.app.start_task(key, worker):
            self._busy = False
            self._render_detail()

    def _handle_recovery_event(self, event: TaskEvent) -> None:
        name = event.key[len(_KEY_PREFIX) :]
        if event.kind == KIND_RESULT:
            self._busy = False
            result = event.payload
            if not isinstance(result, RecoveryResult):
                self._errors[name] = "The recovery service returned an unexpected result."
            elif result.ok and result.password is not None:
                self._secrets[name] = result.password
                self._errors.pop(name, None)
                self.app.logger.protect_secret(result.password.reveal())
                self.app.logger.log(
                    "RECOVERY",
                    f"Password revealed for '{name}'.",
                    status="success",
                )
                if self._pending_action == "copy":
                    self._revealed = False
                    self._copy_secret(name, result.password)
                else:
                    self._revealed = True
                self._pending_action = ""
            else:
                self._pending_action = ""
                self._errors[name] = result.message or "The key could not be recovered."
                self.app.logger.warning(
                    "RECOVERY",
                    f"Password not recovered for '{name}'.",
                    detail=result.status.value if result.status else "",
                )
                self.app.toast_message(self._errors[name], kind="warning")
            if self._selected and self._selected.name == name:
                self._render_detail()
        elif event.kind == KIND_ERROR:
            self._busy = False
            self._pending_action = ""
            self._errors[name] = f"Unexpected recovery error: {event.error}"
            self.app.logger.error(
                "RECOVERY", f"Password recovery failed for '{name}'.", detail=event.error
            )
            self.app.toast_message(self._errors[name], kind="error")
            if self._selected and self._selected.name == name:
                self._render_detail()
        elif event.kind == KIND_CANCELLED:
            self._busy = False
            if self._selected and self._selected.name == name:
                self._render_detail()

    def _copy_secret(self, name: str, secret: Secret) -> None:
        self.app.clipboard.copy(secret.reveal())
        self._revealed = False
        seconds = self.app.clipboard.clear_after_seconds
        suffix = f" It will be cleared in {seconds}s." if seconds else ""
        self.app.toast_message(f"Password for '{name}' copied.{suffix}")
        self.app.logger.log("RECOVERY", f"Password copied for '{name}'.", status="success")
        if self._selected and self._selected.name == name:
            self._render_detail()


def _key_status(profile: SavedProfile) -> str:
    if profile.has_password is True:
        return "Stored"
    if profile.has_password is False:
        return "No key"
    return "Unknown"
