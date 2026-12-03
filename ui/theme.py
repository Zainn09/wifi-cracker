"""Visual language for WiFi Explorer: palette, typography, ttk styling and DPI.

Everything visual is defined once here. Views import colour and font constants
instead of hard-coding hex values, so the dark theme stays consistent and the
app can be re-themed in one place.
"""

from __future__ import annotations

import ctypes
import sys
import tkinter.font as tkfont
from dataclasses import dataclass
from tkinter import ttk

import customtkinter as ctk

# --------------------------------------------------------------------------- palette
BG = "#0B1220"
SURFACE = "#121C2E"
RAISED = "#16233A"
HOVER = "#1A2A45"
BORDER = "#22314D"
TEXT = "#E8EEF9"
MUTED = "#93A4C3"
FAINT = "#5F7197"
ACCENT = "#3B82F6"
ACCENT_HOVER = "#2F6FD8"
ACCENT_SOFT = "#132743"
CYAN = "#22D3EE"
SUCCESS = "#22C55E"
WARN = "#F59E0B"
DANGER = "#EF4444"
DANGER_HOVER = "#DC2626"
WHITE = "#FFFFFF"
BLACK = "#05080F"
TRANSPARENT = "transparent"

SUCCESS_BG = "#0E2A1C"
WARN_BG = "#33240B"
DANGER_BG = "#331417"
INFO_BG = "#122743"
NEUTRAL_BG = "#1A2740"

STATUS_COLORS = {
    "info": (INFO_BG, CYAN),
    "success": (SUCCESS_BG, SUCCESS),
    "warning": (WARN_BG, WARN),
    "error": (DANGER_BG, DANGER),
    "danger": (DANGER_BG, DANGER),
    "neutral": (NEUTRAL_BG, MUTED),
    "muted": (NEUTRAL_BG, MUTED),
}

# --------------------------------------------------------------------------- layout
SIDEBAR_WIDTH = 232
CARD_RADIUS = 12
CARD_PADDING = 20
CONTENT_PADDING_X = 24
CONTENT_PADDING_Y = 18
ROW_HEIGHT = 34
TOPBAR_HEIGHT = 74
STATUSBAR_HEIGHT = 30

NAV_ICONS = {
    "dashboard": "\uE80F",  # Home
    "networks": "\uE701",  # Wi-Fi
    "passwords": "\uE72E",  # Lock
    "generator": "\uE8D7",  # Keyboard
    "audit": "\uE9D9",  # Diagnostic
    "logs": "\uE7C3",  # Page
    "settings": "\uE713",  # Settings
    "about": "\uE946",  # Info
}

NAV_ITEMS = (
    ("dashboard", "Dashboard"),
    ("networks", "Available Networks"),
    ("passwords", "Saved Passwords"),
    ("generator", "Password Generator"),
    ("audit", "Security Audit"),
    ("logs", "Activity Logs"),
    ("settings", "Settings"),
    ("about", "About"),
)


# --------------------------------------------------------------------------- fonts
@dataclass(frozen=True)
class Fonts:
    family: str
    heading_family: str
    mono_family: str
    icon_family: str
    body: tuple
    body_bold: tuple
    small: tuple
    small_bold: tuple
    tiny: tuple
    tiny_bold: tuple
    h1: tuple
    h2: tuple
    h3: tuple
    stat: tuple
    stat_small: tuple
    mono: tuple
    mono_small: tuple
    nav: tuple
    button: tuple
    icon: tuple
    icon_small: tuple


def pick_family(root, candidates: tuple[str, ...], fallback: str) -> str:
    """Return the first installed font family, or the fallback."""
    try:
        available = set(tkfont.families(root))
    except Exception:
        return fallback
    for name in candidates:
        if name in available:
            return name
    return fallback


def build_fonts(root) -> Fonts:
    family = pick_family(
        root, ("Segoe UI Variable Text", "Segoe UI", "Tahoma"), "Segoe UI"
    )
    heading = pick_family(
        root,
        ("Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI", "Tahoma"),
        family,
    )
    mono = pick_family(
        root, ("Cascadia Mono", "Cascadia Code", "Consolas", "Courier New"), "Consolas"
    )
    icon = pick_family(
        root, ("Segoe Fluent Icons", "Segoe MDL2 Assets", "Segoe UI Symbol"), "Segoe UI"
    )
    return Fonts(
        family=family,
        heading_family=heading,
        mono_family=mono,
        icon_family=icon,
        body=(family, 13),
        body_bold=(family, 13, "bold"),
        small=(family, 11),
        small_bold=(family, 11, "bold"),
        tiny=(family, 10),
        tiny_bold=(family, 10, "bold"),
        h1=(heading, 24, "bold"),
        h2=(heading, 18, "bold"),
        h3=(heading, 15, "bold"),
        stat=(heading, 30, "bold"),
        stat_small=(heading, 20, "bold"),
        mono=(mono, 12),
        mono_small=(mono, 11),
        nav=(family, 13),
        button=(family, 13, "bold"),
        icon=(icon, 18),
        icon_small=(icon, 14),
    )


# --------------------------------------------------------------------------- DPI / appearance
def enable_dpi_awareness() -> bool:
    """Make the process per-monitor DPI aware before any Tk window exists."""
    if not sys.platform.startswith("win"):
        return False
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor
        return True
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        return True
    except Exception:
        return False


def apply_appearance(mode: str = "dark") -> None:
    ctk.set_appearance_mode(mode if mode in ("dark", "light", "system") else "dark")


def status_colors(kind: str) -> tuple[str, str]:
    return STATUS_COLORS.get((kind or "").lower(), STATUS_COLORS["neutral"])


# --------------------------------------------------------------------------- ttk
def apply_ttk_style(root, fonts: Fonts | None = None) -> ttk.Style:
    """Apply a dark ttk theme (Treeview, scrollbars, comboboxes, progress)."""
    fonts = fonts or build_fonts(root)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure(
        ".",
        background=BG,
        foreground=TEXT,
        fieldbackground=SURFACE,
        bordercolor=BORDER,
        darkcolor=SURFACE,
        lightcolor=RAISED,
        troughcolor=BG,
        font=fonts.body,
    )

    style.configure(
        "Treeview",
        background=SURFACE,
        fieldbackground=SURFACE,
        foreground=TEXT,
        rowheight=ROW_HEIGHT,
        borderwidth=0,
        relief="flat",
        font=fonts.body,
    )
    style.map(
        "Treeview",
        background=[("selected", ACCENT)],
        foreground=[("selected", WHITE)],
    )
    style.configure(
        "Treeview.Heading",
        background=RAISED,
        foreground=MUTED,
        relief="flat",
        borderwidth=0,
        padding=(10, 9),
        font=fonts.small_bold,
    )
    style.map(
        "Treeview.Heading",
        background=[("active", HOVER)],
        foreground=[("active", TEXT)],
    )

    for orient in ("Vertical", "Horizontal"):
        style.configure(
            f"{orient}.TScrollbar",
            background=BORDER,
            troughcolor=BG,
            bordercolor=BG,
            arrowcolor=MUTED,
            relief="flat",
            borderwidth=0,
            width=12,
        )
        style.map(
            f"{orient}.TScrollbar",
            background=[("active", FAINT), ("pressed", MUTED)],
            arrowcolor=[("active", TEXT)],
        )

    style.configure(
        "TCombobox",
        fieldbackground=RAISED,
        background=RAISED,
        foreground=TEXT,
        arrowcolor=MUTED,
        bordercolor=BORDER,
        lightcolor=RAISED,
        darkcolor=RAISED,
        padding=(10, 7),
        relief="flat",
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", RAISED), ("disabled", SURFACE)],
        foreground=[("disabled", FAINT)],
        bordercolor=[("focus", ACCENT), ("hover", FAINT)],
        arrowcolor=[("hover", TEXT)],
    )
    root.option_add("*TCombobox*Listbox.background", RAISED)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", WHITE)
    root.option_add("*TCombobox*Listbox.font", fonts.body)

    style.configure(
        "TEntry",
        fieldbackground=RAISED,
        foreground=TEXT,
        insertcolor=TEXT,
        bordercolor=BORDER,
        lightcolor=RAISED,
        darkcolor=RAISED,
        padding=(10, 7),
        relief="flat",
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", ACCENT)],
        fieldbackground=[("disabled", SURFACE)],
    )

    style.configure(
        "TProgressbar",
        background=ACCENT,
        troughcolor=SURFACE,
        bordercolor=SURFACE,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        thickness=8,
    )

    style.configure("TSeparator", background=BORDER)
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT, font=fonts.body)
    return style


def configure_window(window) -> None:
    """Common window chrome: background, min size and grid weights."""
    window.configure(fg_color=BG)
    window.grid_columnconfigure(0, weight=1)
    window.grid_rowconfigure(0, weight=1)
