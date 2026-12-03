"""Settings: scan, logging, clipboard and storage preferences.

Everything here maps to :class:`config.AppConfig`. Saving validates and writes the
JSON file atomically, then applies runtime-visible values without restarting.
"""

from __future__ import annotations

from tkinter import messagebox

import customtkinter as ctk

from config import LOG_LEVELS
from ui import theme
from ui.views.base import BaseView
from ui.widgets import Badge, Card

_INTERVALS = (
    (15, "15 seconds"),
    (30, "30 seconds"),
    (60, "1 minute"),
    (120, "2 minutes"),
    (300, "5 minutes"),
    (600, "10 minutes"),
)
_CLIPBOARD = (
    (0, "Off (never clear)"),
    (15, "15 seconds"),
    (30, "30 seconds"),
    (60, "1 minute"),
    (120, "2 minutes"),
)
_INTERVAL_LABELS = {label: value for value, label in _INTERVALS}
_INTERVAL_BY_VALUE = {value: label for value, label in _INTERVALS}
_CLIPBOARD_LABELS = {label: value for value, label in _CLIPBOARD}
_CLIPBOARD_BY_VALUE = {value: label for value, label in _CLIPBOARD}


class SettingsView(BaseView):
    key = "settings"
    title = "Settings"
    subtitle = "Preferences persisted to data/config.json on this machine."
    icon = theme.NAV_ICONS["settings"]

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._loading = False
        self._dirty = False
        self._build()
        self._load()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_columnconfigure(1, weight=1)

        self.state_badge = Badge(
            header, text="All changes saved", kind="success", dot=True, fonts=self.fonts
        )
        self.state_badge.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            header,
            text="Preferences stay on this machine and never contain credentials.",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
        ).grid(row=0, column=1, sticky="w", padx=(12, 0))

        self.reset_button = ctk.CTkButton(
            header,
            text="Reset defaults",
            command=self.reset,
            width=122,
            height=34,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.DANGER_HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        )
        self.reset_button.grid(row=0, column=2, padx=(10, 6))

        self.save_button = ctk.CTkButton(
            header,
            text="Save changes",
            command=self.save,
            width=124,
            height=34,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
        )
        self.save_button.grid(row=0, column=3)

        scroll = ctk.CTkScrollableFrame(
            self,
            fg_color=theme.TRANSPARENT,
            corner_radius=0,
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.HOVER,
        )
        scroll.grid(row=1, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)

        self._build_scanning(scroll, row=0)
        self._build_privacy(scroll, row=1)
        self._build_storage(scroll, row=2)

    def _build_scanning(self, parent, *, row: int) -> None:
        card = Card(
            parent,
            title="Scanning",
            subtitle="Control automatic discovery on the Available Networks page.",
            padding=18,
            fonts=self.fonts,
        )
        card.grid(row=row, column=0, sticky="ew", pady=(0, 10))
        card.body.grid_columnconfigure(1, weight=1)

        self.auto_var = ctk.BooleanVar(value=False)
        self.auto_switch = ctk.CTkSwitch(
            card.body,
            text="Auto-refresh networks while the page is open",
            variable=self.auto_var,
            command=self._mark_dirty,
            font=self.fonts.small,
            text_color=theme.TEXT,
            progress_color=theme.ACCENT,
            button_color=theme.TEXT,
            button_hover_color=theme.WHITE,
            fg_color=theme.BORDER,
        )
        self.auto_switch.grid(row=0, column=0, columnspan=2, sticky="w")

        ctk.CTkLabel(
            card.body,
            text="Refresh interval",
            font=self.fonts.small_bold,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(14, 0))
        self.interval_var = ctk.StringVar(value=_INTERVAL_BY_VALUE[30])
        self.interval_menu = self._option_menu(
            card.body, self.interval_var, tuple(_INTERVAL_LABELS)
        )
        self.interval_menu.grid(row=1, column=1, sticky="e", pady=(14, 0))
        ctk.CTkLabel(
            card.body,
            text="The scan service enforces a 15-second floor, even if a value is lower.",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

    def _build_privacy(self, parent, *, row: int) -> None:
        card = Card(
            parent,
            title="Privacy & logging",
            subtitle="Redaction is always on; these settings control retention and convenience.",
            padding=18,
            fonts=self.fonts,
        )
        card.grid(row=row, column=0, sticky="ew", pady=(0, 10))
        card.body.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            card.body,
            text="Minimum log level",
            font=self.fonts.small_bold,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.level_var = ctk.StringVar(value="INFO")
        self.level_menu = self._option_menu(
            card.body, self.level_var, LOG_LEVELS
        )
        self.level_menu.grid(row=0, column=1, sticky="e")
        ctk.CTkLabel(
            card.body,
            text="Applies immediately. Existing entries stay in the buffer until cleared.",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))

        ctk.CTkLabel(
            card.body,
            text="Clear clipboard after",
            font=self.fonts.small_bold,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=2, column=0, sticky="w", pady=(14, 0))
        self.clipboard_var = ctk.StringVar(value=_CLIPBOARD_BY_VALUE[30])
        self.clipboard_menu = self._option_menu(
            card.body, self.clipboard_var, tuple(_CLIPBOARD_LABELS)
        )
        self.clipboard_menu.grid(row=2, column=1, sticky="e", pady=(14, 0))
        ctk.CTkLabel(
            card.body,
            text="Copied passwords and log entries are removed from the clipboard automatically.",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))

        self.confirm_var = ctk.BooleanVar(value=True)
        self.confirm_switch = ctk.CTkSwitch(
            card.body,
            text="Confirm before large candidate exports",
            variable=self.confirm_var,
            command=self._mark_dirty,
            font=self.fonts.small,
            text_color=theme.TEXT,
            progress_color=theme.ACCENT,
            button_color=theme.TEXT,
            button_hover_color=theme.WHITE,
            fg_color=theme.BORDER,
        )
        self.confirm_switch.grid(row=4, column=0, columnspan=2, sticky="w", pady=(16, 0))

    def _build_storage(self, parent, *, row: int) -> None:
        card = Card(
            parent,
            title="Storage & about this app",
            subtitle="Local-only files. Nothing is uploaded and there is no telemetry.",
            padding=18,
            fonts=self.fonts,
        )
        card.grid(row=row, column=0, sticky="ew")
        card.body.grid_columnconfigure(1, weight=1)

        config_path = str(self.app.config_path)
        log_path = self.app.logger.log_file_path()
        rows = (
            ("Preferences file", config_path, True),
            ("Activity log file", str(log_path) if log_path else "disabled", True),
            ("Telemetry", "None — the app makes no outbound network calls", False),
        )
        for index, (label, value, mono) in enumerate(rows):
            ctk.CTkLabel(
                card.body,
                text=label,
                font=self.fonts.small_bold,
                text_color=theme.TEXT,
                anchor="w",
            ).grid(row=index, column=0, sticky="nw", pady=(0 if index == 0 else 8, 0))
            ctk.CTkLabel(
                card.body,
                text=value,
                font=self.fonts.mono_small if mono else self.fonts.small,
                text_color=theme.MUTED,
                anchor="w",
                justify="left",
                wraplength=620,
            ).grid(
                row=index,
                column=1,
                sticky="w",
                padx=(16, 0),
                pady=(0 if index == 0 else 8, 0),
            )

        ctk.CTkLabel(
            card.body,
            text=(
                "Reset restores every preference on this page to its default. "
                "It does not delete logs, profiles or generated files."
            ),
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=720,
        ).grid(row=len(rows), column=0, columnspan=2, sticky="w", pady=(16, 0))

    def _option_menu(self, parent, variable, values) -> ctk.CTkOptionMenu:
        return ctk.CTkOptionMenu(
            parent,
            variable=variable,
            values=list(values),
            command=lambda _value: self._mark_dirty(),
            width=180,
            height=34,
            corner_radius=8,
            fg_color=theme.RAISED,
            button_color=theme.HOVER,
            button_hover_color=theme.BORDER,
            dropdown_fg_color=theme.SURFACE,
            dropdown_hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small,
            dropdown_font=self.fonts.small,
        )

    # ------------------------------------------------------------------ state
    def on_show(self) -> None:
        self.app.set_page_subtitle(self.subtitle)
        self._load()

    def _load(self) -> None:
        settings = self.app.settings
        self._loading = True
        try:
            self.auto_var.set(bool(settings.auto_scan))
            self.interval_var.set(
                _INTERVAL_BY_VALUE.get(
                    int(settings.scan_interval_seconds),
                    _INTERVAL_BY_VALUE[30],
                )
            )
            self.level_var.set(
                settings.log_level if settings.log_level in LOG_LEVELS else "INFO"
            )
            self.clipboard_var.set(
                _CLIPBOARD_BY_VALUE.get(
                    int(settings.clipboard_clear_seconds),
                    _CLIPBOARD_BY_VALUE[30],
                )
            )
            self.confirm_var.set(bool(settings.confirm_large_exports))
        finally:
            self._loading = False
        self._set_dirty(False)

    def _mark_dirty(self) -> None:
        if not self._loading:
            self._set_dirty(True)

    def _set_dirty(self, dirty: bool) -> None:
        self._dirty = dirty
        if dirty:
            self.state_badge.set("Unsaved changes", "warning")
        else:
            self.state_badge.set("All changes saved", "success")

    def _collect(self) -> bool:
        interval = _INTERVAL_LABELS.get(self.interval_var.get())
        clipboard = _CLIPBOARD_LABELS.get(self.clipboard_var.get())
        level = self.level_var.get()
        if interval is None or clipboard is None or level not in LOG_LEVELS:
            self.app.toast_message("Some settings values are invalid.", kind="error")
            return False
        settings = self.app.settings
        settings.auto_scan = bool(self.auto_var.get())
        settings.scan_interval_seconds = interval
        settings.clipboard_clear_seconds = clipboard
        settings.log_level = level
        settings.confirm_large_exports = bool(self.confirm_var.get())
        settings.validated()
        return True

    # ------------------------------------------------------------------ actions
    def save(self) -> None:
        if not self._collect():
            return
        try:
            self.app.save_settings()
        except OSError as exc:
            self.app.logger.error(
                "SYSTEM", "Could not save preferences.", detail=str(exc)
            )
            self.app.toast_message(f"Could not save preferences: {exc}", kind="error")
            return
        self._load()
        self.app.logger.log("UI", "Preferences saved.", status="success")
        self.app.toast_message("Preferences saved.")
        self._refresh_pages()

    def reset(self) -> None:
        if not messagebox.askyesno(
            "Reset preferences?",
            "Restore every preference on this page to its default value?\n\n"
            "Logs, profiles and generated files are not changed.",
            parent=self,
        ):
            return
        try:
            self.app.reset_settings()
        except OSError as exc:
            self.app.logger.error(
                "SYSTEM", "Could not reset preferences.", detail=str(exc)
            )
            self.app.toast_message(f"Could not reset preferences: {exc}", kind="error")
            return
        self._load()
        self.app.logger.log("UI", "Preferences reset to defaults.", status="info")
        self.app.toast_message("Preferences reset to defaults.")
        self._refresh_pages()

    def _refresh_pages(self) -> None:
        logs = self.app.get_view("logs")
        refresh = getattr(logs, "refresh", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:
                pass
