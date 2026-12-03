"""About: purpose, safety model, environment details and the MIT license."""

from __future__ import annotations

import customtkinter as ctk

from config import APP_NAME, APP_TAGLINE, APP_VERSION
from ui import theme
from ui.views.base import BaseView
from ui.widgets import Badge, Card
from utils import paths

_WHAT_IT_DOES = (
    "Discover nearby access points with signal, band, channel and security details.",
    "Recover keys for Wi-Fi profiles saved on this Windows account, one at a time.",
    "Generate and clean candidate lists entirely offline, with streamed exports.",
    "Score candidate strength and run one authorized, gated live check.",
)

_SAFETY = (
    "No credential ever enters logs, configuration files or telemetry.",
    "Passwords stay masked until you explicitly reveal or copy them.",
    "Clipboard copies are cleared automatically after the configured delay.",
    "Live checks require the typed SSID, ownership attestation and a single-use token.",
    "One candidate per authorization, with a cooldown and a hard attempt budget.",
    "Temporary verification profiles are always removed, even after a failure.",
)

_OUT_OF_SCOPE = (
    "Live brute force, dictionary attacks against real networks or password spraying",
    "WPS, PMKID or handshake capture and cracking",
    "Credential interception, phishing or rogue access points",
    "Authentication bypass or enterprise 802.1X credential testing",
)


class AboutView(BaseView):
    key = "about"
    title = "About"
    subtitle = "Purpose, safety model, privacy guarantees and license."
    icon = theme.NAV_ICONS["about"]

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._license_dialog: "_LicenseDialog | None" = None
        self._build()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        scroll = ctk.CTkScrollableFrame(
            self,
            fg_color=theme.TRANSPARENT,
            corner_radius=0,
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.HOVER,
        )
        scroll.grid(row=0, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1, uniform="about")
        scroll.grid_columnconfigure(1, weight=1, uniform="about")

        self._build_hero(scroll)
        self._build_list_card(
            scroll,
            row=1,
            column=0,
            title="What it does",
            subtitle="Four local workflows, each with explicit limits.",
            items=_WHAT_IT_DOES,
            padx=(0, 6),
        )
        self._build_list_card(
            scroll,
            row=1,
            column=1,
            title="Safety model",
            subtitle="Enforced in code, not just in documentation.",
            items=_SAFETY,
            padx=(6, 0),
        )
        self._build_out_of_scope(scroll, row=2)
        self._build_environment(scroll, row=3)
        self._build_license_card(scroll, row=4)

    def _build_hero(self, parent) -> None:
        card = Card(
            parent,
            padding=24,
            border_color=theme.ACCENT,
            fonts=self.fonts,
        )
        card.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        card.body.grid_columnconfigure(1, weight=1)

        mark = ctk.CTkFrame(
            card.body, width=64, height=64, corner_radius=18, fg_color=theme.ACCENT
        )
        mark.grid(row=0, column=0, rowspan=3, padx=(0, 18), sticky="n")
        mark.grid_propagate(False)
        ctk.CTkLabel(
            mark,
            text=theme.NAV_ICONS["networks"],
            font=(self.fonts.icon_family, 30),
            text_color=theme.WHITE,
        ).place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkLabel(
            card.body,
            text=APP_NAME,
            font=self.fonts.h1,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(
            card.body,
            text=APP_TAGLINE,
            font=self.fonts.body,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=620,
        ).grid(row=1, column=1, sticky="w", pady=(2, 0))
        ctk.CTkLabel(
            card.body,
            text=(
                "A local-first Windows desktop app for inspecting Wi-Fi, recovering your own "
                "saved keys, preparing offline candidate lists and auditing policy. Every "
                "network-affecting action is opt-in and authorization-gated."
            ),
            font=self.fonts.small,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=700,
        ).grid(row=2, column=1, sticky="w", pady=(8, 0))

        badges = ctk.CTkFrame(card.body, fg_color=theme.TRANSPARENT)
        badges.grid(row=3, column=1, sticky="w", pady=(14, 0))
        Badge(
            badges, text=f"VERSION {APP_VERSION}", kind="info", fonts=self.fonts
        ).grid(row=0, column=0, padx=(0, 6))
        Badge(
            badges, text="LOCAL ONLY", kind="success", dot=True, fonts=self.fonts
        ).grid(row=0, column=1, padx=(0, 6))
        Badge(badges, text="MIT LICENSE", kind="neutral", fonts=self.fonts).grid(
            row=0, column=2
        )

    def _build_list_card(
        self,
        parent,
        *,
        row: int,
        column: int,
        title: str,
        subtitle: str,
        items: tuple[str, ...],
        padx: tuple[int, int],
    ) -> None:
        card = Card(
            parent,
            title=title,
            subtitle=subtitle,
            padding=18,
            fonts=self.fonts,
        )
        card.grid(row=row, column=column, sticky="nsew", padx=padx, pady=(0, 10))
        card.body.grid_columnconfigure(0, weight=1)
        for index, item in enumerate(items):
            ctk.CTkLabel(
                card.body,
                text=f"•  {item}",
                font=self.fonts.small,
                text_color=theme.MUTED,
                anchor="w",
                justify="left",
                wraplength=410,
            ).grid(row=index, column=0, sticky="w", pady=3)

    def _build_out_of_scope(self, parent, *, row: int) -> None:
        card = Card(
            parent,
            title="Deliberately out of scope",
            subtitle="This app never performs these actions and exposes no API for them.",
            padding=18,
            border_color=theme.DANGER,
            fonts=self.fonts,
        )
        card.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        card.body.grid_columnconfigure(0, weight=1, uniform="scope")
        card.body.grid_columnconfigure(1, weight=1, uniform="scope")
        for index, item in enumerate(_OUT_OF_SCOPE):
            ctk.CTkLabel(
                card.body,
                text=f"•  {item}",
                font=self.fonts.small,
                text_color=theme.WARN,
                anchor="w",
                justify="left",
                wraplength=430,
            ).grid(
                row=index // 2,
                column=index % 2,
                sticky="w",
                padx=(0, 12) if index % 2 == 0 else (12, 0),
                pady=3,
            )

    def _build_environment(self, parent, *, row: int) -> None:
        card = Card(
            parent,
            title="This machine",
            subtitle="Read-only environment details used for diagnostics.",
            padding=18,
            fonts=self.fonts,
        )
        card.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        card.body.grid_columnconfigure(1, weight=1)
        card.body.grid_columnconfigure(3, weight=1)

        log_path = self.app.logger.log_file_path()
        backend = self.app.backend_label.cget("text").replace("backend: ", "")
        rows = (
            ("Windows", "Yes" if self.app.platform.windows else "No (unsupported)"),
            ("WLAN API", "Available" if self.app.platform.wlanapi else "Unavailable"),
            ("Privileges", "Administrator" if self.app.platform.admin else "Standard user"),
            ("Python", self.app.platform.python),
            ("Active backend", backend),
            ("Preferences", str(self.app.config_path)),
            ("Activity log", str(log_path) if log_path else "Disabled"),
        )
        for index, (label, value) in enumerate(rows):
            column = 0 if index < 4 else 2
            line = index if index < 4 else index - 4
            ctk.CTkLabel(
                card.body,
                text=label,
                font=self.fonts.small_bold,
                text_color=theme.TEXT,
                anchor="w",
            ).grid(row=line, column=column, sticky="nw", pady=(0 if line == 0 else 7, 0))
            ctk.CTkLabel(
                card.body,
                text=value,
                font=self.fonts.mono_small,
                text_color=theme.MUTED,
                anchor="w",
                justify="left",
                wraplength=370,
            ).grid(
                row=line,
                column=column + 1,
                sticky="w",
                padx=(12, 24),
                pady=(0 if line == 0 else 7, 0),
            )

    def _build_license_card(self, parent, *, row: int) -> None:
        card = Card(
            parent,
            title="License & credits",
            subtitle="MIT licensed. Built with Python, CustomTkinter and the Windows WLAN API.",
            padding=18,
            fonts=self.fonts,
        )
        card.grid(row=row, column=0, columnspan=2, sticky="ew")
        card.body.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            card.body,
            text=(
                "Copyright © 2026 Zainn09. Provided as-is, without warranty. "
                "Use it only on networks and machines you own or are explicitly permitted "
                "to test. No data leaves this computer."
            ),
            font=self.fonts.small,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=720,
        ).grid(row=0, column=0, sticky="w")
        actions = ctk.CTkFrame(card.body, fg_color=theme.TRANSPARENT)
        actions.grid(row=1, column=0, sticky="w", pady=(14, 0))
        ctk.CTkButton(
            actions,
            text="View license",
            command=self.show_license,
            width=112,
            height=32,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        ).grid(row=0, column=0, padx=(0, 8))
        ctk.CTkButton(
            actions,
            text="Copy diagnostics",
            command=self.copy_diagnostics,
            width=136,
            height=32,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
        ).grid(row=0, column=1)

    # ------------------------------------------------------------------ lifecycle
    def on_show(self) -> None:
        self.app.set_page_subtitle(self.subtitle)

    def on_hide(self) -> None:
        self._close_license()

    # ------------------------------------------------------------------ actions
    def copy_diagnostics(self) -> None:
        log_path = self.app.logger.log_file_path()
        backend = self.app.backend_label.cget("text").replace("backend: ", "")
        lines = (
            f"{APP_NAME} {APP_VERSION}",
            f"Tagline: {APP_TAGLINE}",
            f"Windows: {self.app.platform.windows}",
            f"WLAN API: {self.app.platform.wlanapi}",
            f"Administrator: {self.app.platform.admin}",
            f"Python: {self.app.platform.python}",
            f"Backend: {backend}",
            f"Preferences: {self.app.config_path}",
            f"Activity log: {log_path or 'disabled'}",
            "Telemetry: none",
            "Credentials: never included in diagnostics",
        )
        self.app.clipboard.copy("\n".join(lines))
        self.app.logger.log("UI", "Diagnostics copied (no secrets).", status="info")
        self.app.toast_message("Diagnostics copied without credentials.")

    def show_license(self) -> None:
        if self._license_dialog is not None:
            try:
                if self._license_dialog.winfo_exists():
                    self._license_dialog.lift()
                    self._license_dialog.focus_force()
                    return
            except Exception:
                pass
            self._license_dialog = None
        self._license_dialog = _LicenseDialog(self, self.app, on_close=self._license_closed)

    def _license_closed(self) -> None:
        self._license_dialog = None

    def _close_license(self) -> None:
        dialog = self._license_dialog
        if dialog is None:
            return
        try:
            dialog.close()
        except Exception:
            self._license_dialog = None


class _LicenseDialog(ctk.CTkToplevel):
    """Small modal viewer for the bundled MIT license text."""

    def __init__(self, master, app, *, on_close=None) -> None:
        super().__init__(master)
        self.app = app
        self.fonts = app.fonts
        self._on_close = on_close
        self._closed = False

        self.title("License")
        self.configure(fg_color=theme.BG)
        self.minsize(560, 440)
        self.geometry("720x600")
        self.transient(master.winfo_toplevel())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _event: self.close())

        self._build()
        self.after(30, self._activate)

    def _build(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(18, 10))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text="MIT License",
            font=self.fonts.h2,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            header,
            text="Bundled with WiFi Explorer · Copyright (c) 2026 Zainn09",
            font=self.fonts.tiny,
            text_color=theme.MUTED,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        self.text = ctk.CTkTextbox(
            self,
            fg_color=theme.SURFACE,
            border_color=theme.BORDER,
            border_width=1,
            corner_radius=10,
            text_color=theme.MUTED,
            font=self.fonts.mono_small,
            wrap="word",
        )
        self.text.grid(row=1, column=0, sticky="nsew", padx=20, pady=0)
        self.text.insert("1.0", self._license_text())
        self.text.configure(state="disabled")

        footer = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        footer.grid(row=2, column=0, sticky="ew", padx=20, pady=(10, 18))
        footer.grid_columnconfigure(0, weight=1)
        self.copy_button = ctk.CTkButton(
            footer,
            text="Copy license",
            command=self.copy_license,
            width=118,
            height=32,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        )
        self.copy_button.grid(row=0, column=0, sticky="w")
        ctk.CTkButton(
            footer,
            text="Close",
            command=self.close,
            width=82,
            height=32,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
        ).grid(row=0, column=1, sticky="e")

    def _license_text(self) -> str:
        try:
            return (paths.project_root() / "LICENSE").read_text(encoding="utf-8")
        except OSError:
            return (
                "MIT License\n\nCopyright (c) 2026 Zainn09\n\n"
                "Permission is hereby granted, free of charge, to any person obtaining a copy "
                "of this software and associated documentation files (the \"Software\"), to "
                "deal in the Software without restriction, including without limitation the "
                "rights to use, copy, modify, merge, publish, distribute, sublicense, and/or "
                "sell copies of the Software, subject to the conditions of the MIT License.\n\n"
                "THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND."
            )

    def copy_license(self) -> None:
        try:
            self.clipboard_clear()
            self.clipboard_append(self._license_text())
            self.update_idletasks()
        except Exception as exc:
            self.app.toast_message(f"Could not copy the license: {exc}", kind="error")
            return
        self.app.toast_message("License text copied.")

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.grab_release()
        except Exception:
            pass
        callback = self._on_close
        self._on_close = None
        try:
            self.destroy()
        finally:
            if callback is not None:
                callback()

    def _activate(self) -> None:
        if self._closed:
            return
        try:
            self.update_idletasks()
            width, height = 720, 600
            parent = self.master.winfo_toplevel()
            parent.update_idletasks()
            x = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
            y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 2)
            self.geometry(f"{width}x{height}+{x}+{y}")
            self.lift()
            self.grab_set()
            self.focus_force()
        except Exception:
            pass
