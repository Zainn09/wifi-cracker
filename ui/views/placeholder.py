"""Temporary page used until a view lands (and as a safe load-failure fallback)."""

from __future__ import annotations

from ui import theme
from ui.views.base import BaseView
from ui.widgets import Card, EmptyState


class PlaceholderView(BaseView):
    def __init__(self, master, app, spec=None) -> None:
        super().__init__(master, app)
        if spec is not None:
            self.key = spec.key
            self.title = spec.title
            self.subtitle = spec.subtitle
            self.icon = spec.icon

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        card = Card(self, padding=40, fonts=self.fonts)
        card.grid(row=1, column=0, sticky="nsew", padx=60, pady=30)
        card.body.grid_rowconfigure(0, weight=1)
        card.body.grid_columnconfigure(0, weight=1)
        EmptyState(
            card.body,
            icon=self.icon or "\uE946",
            title=f"{self.title} is being prepared",
            description=(
                self.subtitle
                or "This page will be wired to the local services in the next milestone."
            ),
            fonts=self.fonts,
        ).grid(row=0, column=0, sticky="nsew")

    def on_show(self) -> None:
        self.app.set_page_subtitle(self.subtitle or "Coming soon")
