"""Base class for routed pages.

Views are constructed lazily by :class:`ui.app.App`, receive every task event and
are expected to touch the UI only from the Tk thread.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import customtkinter as ctk

from ui import theme
from ui.theme import Fonts

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ui.app import App
    from utils.threading_utils import TaskEvent


class BaseView(ctk.CTkFrame):
    key = ""
    title = "Page"
    subtitle = ""
    icon = ""

    def __init__(self, master, app: "App") -> None:
        super().__init__(master, fg_color=theme.BG, corner_radius=0)
        self.app = app
        self.fonts: Fonts = app.fonts
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

    # ------------------------------------------------------------------ hooks
    def on_show(self) -> None:
        """Called every time the page becomes visible."""

    def on_hide(self) -> None:
        """Called when the user navigates away."""

    def on_settings_changed(self) -> None:
        """Called after preferences change, so views can re-read them."""

    def on_shortcut(self, action: str) -> bool:
        """Handle a global shortcut. Return True when consumed."""
        return False

    def handle_task_event(self, event: "TaskEvent") -> None:
        """Receive queue events for tasks this view started."""

    def refresh(self) -> None:
        """Optional explicit refresh hook used by the dashboard quick actions."""
