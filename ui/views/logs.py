"""Activity Logs: live, filterable, exportable history of local activity.

The logger redacts secrets before an entry ever reaches this page, so the table
and every export are safe to share. The view polls the logger on the Tk thread
instead of mutating widgets from worker callbacks.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from ui import theme
from ui.views.base import BaseView
from ui.widgets import Card, DataTable, TableColumn
from utils.logger import CATEGORIES, LEVELS, LogEntry

_ALL_CATEGORIES = "All categories"
_ALL_LEVELS = "All levels"
_POLL_MS = 1200

_TAG_BY_ENTRY = {
    "error": "error",
    "warning": "weak",
    "success": "success",
    "info": "",
}


class LogsView(BaseView):
    key = "logs"
    title = "Activity Logs"
    subtitle = "Secret-redacted local activity history with filters and export."
    icon = theme.NAV_ICONS["logs"]

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._entries: list[LogEntry] = []
        self._signature: tuple = ()
        self._poll_after: str | None = None
        self._live = True
        self._build()
        self._refresh(force=True)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        controls = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        controls.grid(row=0, column=0, sticky="ew")
        controls.grid_columnconfigure(1, weight=1)

        self.search_var = ctk.StringVar(value="")
        self.search = ctk.CTkEntry(
            controls,
            placeholder_text="Search messages, details or categories…",
            textvariable=self.search_var,
            font=self.fonts.body,
            height=34,
            width=310,
            corner_radius=8,
            fg_color=theme.RAISED,
            border_color=theme.BORDER,
        )
        self.search.grid(row=0, column=0, sticky="w")
        self.search_var.trace_add("write", lambda *_args: self._refresh(force=True))

        self.category_var = ctk.StringVar(value=_ALL_CATEGORIES)
        self.category_menu = self._menu(
            controls, self.category_var, (_ALL_CATEGORIES, *CATEGORIES)
        )
        self.category_menu.grid(row=0, column=1, sticky="w", padx=(10, 0))

        self.level_var = ctk.StringVar(value=_ALL_LEVELS)
        self.level_menu = self._menu(
            controls, self.level_var, (_ALL_LEVELS, *LEVELS)
        )
        self.level_menu.grid(row=0, column=2, sticky="w", padx=(8, 0))

        self.live_var = ctk.BooleanVar(value=True)
        self.live_switch = ctk.CTkSwitch(
            controls,
            text="Live",
            variable=self.live_var,
            command=self._toggle_live,
            font=self.fonts.small,
            text_color=theme.MUTED,
            progress_color=theme.ACCENT,
            button_color=theme.TEXT,
            button_hover_color=theme.WHITE,
            fg_color=theme.BORDER,
        )
        self.live_switch.grid(row=0, column=3, padx=(14, 6))

        self.clear_button = ctk.CTkButton(
            controls,
            text="Clear",
            command=self.clear,
            width=74,
            height=34,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.DANGER_HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        )
        self.clear_button.grid(row=0, column=4, padx=(0, 6))

        self.export_button = ctk.CTkButton(
            controls,
            text="Export…",
            command=self.export,
            width=88,
            height=34,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
        )
        self.export_button.grid(row=0, column=5)

        self.count_label = ctk.CTkLabel(
            self,
            text="",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
        )
        self.count_label.grid(row=1, column=0, sticky="ew", pady=(8, 8))

        table_card = Card(
            self,
            title="Recorded activity",
            subtitle=(
                "Only entries at or above the configured log level are captured. "
                "Passwords are masked before they reach this table."
            ),
            padding=16,
            fonts=self.fonts,
        )
        table_card.grid(row=2, column=0, sticky="nsew")
        table_card.body.grid_rowconfigure(0, weight=1)
        table_card.body.grid_columnconfigure(0, weight=1)

        self.table = DataTable(
            table_card.body,
            [
                TableColumn("time", "Time", 112),
                TableColumn("level", "Level", 78),
                TableColumn("category", "Category", 100),
                TableColumn("message", "Message", 390),
                TableColumn("detail", "Detail", 230),
            ],
            height=16,
            empty_text="No log entries match the current filters.",
            fonts=self.fonts,
        )
        self.table.grid(row=0, column=0, sticky="nsew")
        self.table.on_select(self._on_select)
        self.table.tree.bind("<Return>", lambda _event: self.copy_selected())

        detail_card = Card(
            self,
            title="Selected entry",
            padding=14,
            fonts=self.fonts,
        )
        detail_card.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        detail_card.body.grid_columnconfigure(0, weight=1)
        self.detail_label = ctk.CTkLabel(
            detail_card.body,
            text="Select a row to read the full message and detail.",
            font=self.fonts.small,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=1080,
        )
        self.detail_label.grid(row=0, column=0, sticky="w")
        self.copy_button = ctk.CTkButton(
            detail_card.body,
            text="Copy entry",
            command=self.copy_selected,
            width=100,
            height=28,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        )
        self.copy_button.grid(row=0, column=1, sticky="e", padx=(10, 0))

    def _menu(self, parent, variable, values) -> ctk.CTkOptionMenu:
        return ctk.CTkOptionMenu(
            parent,
            variable=variable,
            values=list(values),
            command=lambda _value: self._refresh(force=True),
            width=142,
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

    # ------------------------------------------------------------------ lifecycle
    def on_show(self) -> None:
        self.app.set_page_subtitle(self.subtitle)
        self._live = bool(self.live_var.get())
        self._refresh(force=True)
        self._schedule_poll()

    def on_hide(self) -> None:
        self._cancel_poll()

    def on_shortcut(self, action: str) -> bool:
        if action == "search":
            self.search.focus_set()
            return True
        if action == "copy":
            self.copy_selected()
            return True
        if action == "escape":
            if str(self.search_var.get()):
                self.search_var.set("")
                return True
            return False
        return False

    # ------------------------------------------------------------------ filters
    def refresh(self) -> None:
        """Force a full re-read; used after preferences or logs change elsewhere."""
        self._refresh(force=True)

    def _filter_values(self) -> tuple[str | None, str | None, str]:
        category = self.category_var.get()
        level = self.level_var.get()
        return (
            None if category == _ALL_CATEGORIES else category,
            None if level == _ALL_LEVELS else level,
            self.search_var.get().strip(),
        )

    def _filtered(self) -> list[LogEntry]:
        category, level, search = self._filter_values()
        return self.app.logger.filter(category=category, level=level, search=search)

    # ------------------------------------------------------------------ polling
    def _schedule_poll(self) -> None:
        if self._poll_after is not None or not self._live:
            return
        self._poll_after = self.after(_POLL_MS, self._poll_tick)

    def _cancel_poll(self) -> None:
        if self._poll_after is not None:
            try:
                self.after_cancel(self._poll_after)
            except Exception:
                pass
            self._poll_after = None

    def _poll_tick(self) -> None:
        self._poll_after = None
        if not self._live:
            return
        self._refresh()
        if self.winfo_ismapped():
            self._schedule_poll()

    def _toggle_live(self) -> None:
        self._live = bool(self.live_var.get())
        if self._live:
            self._refresh(force=True)
            self._schedule_poll()
            self.count_label.configure(text_color=theme.FAINT)
            self.app.toast_message("Live log updates resumed.")
        else:
            self._cancel_poll()
            self.count_label.configure(text_color=theme.WARN)
            self._refresh(force=True)
            self.app.toast_message("Live log updates paused.")

    # ------------------------------------------------------------------ render
    def _refresh(self, *, force: bool = False) -> None:
        entries = self.app.logger.entries()
        signature = (
            len(entries),
            entries[-1].timestamp if entries else None,
            self._filter_values(),
            self._live,
        )
        if not force and signature == self._signature:
            return
        self._signature = signature
        self._entries = list(reversed(self._filtered()))
        rows = []
        for index, entry in enumerate(self._entries):
            rows.append(
                {
                    "_iid": f"{index}-{entry.timestamp.timestamp()}-{entry.category}",
                    "_tag": _TAG_BY_ENTRY.get(entry.status, ""),
                    "time": entry.timestamp.strftime("%m-%d %H:%M:%S"),
                    "level": entry.level,
                    "category": entry.category,
                    "message": entry.message,
                    "detail": entry.detail,
                }
            )
        self.table.set_rows(rows)
        total = len(entries)
        shown = len(rows)
        state = "live" if self._live else "paused"
        self.count_label.configure(
            text=(
                f"Showing {shown:,} of {total:,} entries · updates {state} · "
                f"log level {self.app.settings.log_level}"
            )
        )
        if shown == 0:
            self.detail_label.configure(
                text="No entry selected. Entries appear here as soon as they are recorded."
            )

    def _on_select(self, row: dict | None) -> None:
        if row is None:
            self.detail_label.configure(
                text="No entry selected. Entries appear here as soon as they are recorded."
            )
            return
        entry = self._entry_for(row)
        if entry is None:
            return
        stamp = entry.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        detail = entry.detail or "No additional detail."
        self.detail_label.configure(
            text=(
                f"{stamp} · {entry.level} · {entry.category} · status {entry.status}\n"
                f"{entry.message}\n{detail}"
            ),
            text_color=theme.TEXT,
        )

    def _entry_for(self, row: dict) -> LogEntry | None:
        iid = str(row.get("_iid", ""))
        index_text = iid.split("-", 1)[0]
        try:
            index = int(index_text)
        except ValueError:
            return None
        if 0 <= index < len(self._entries):
            return self._entries[index]
        return None

    # ------------------------------------------------------------------ actions
    def copy_selected(self) -> None:
        row = self.table.selected_row()
        if row is None:
            self.app.toast_message("Select a log entry first.", kind="warning")
            return
        entry = self._entry_for(row)
        if entry is None:
            return
        self.app.clipboard.copy(entry.as_line())
        seconds = self.app.clipboard.clear_after_seconds
        suffix = f" Cleared in {seconds}s." if seconds else ""
        self.app.toast_message(f"Log entry copied.{suffix}")

    def clear(self) -> None:
        total = len(self.app.logger.entries())
        if total == 0:
            self.app.toast_message("The activity log is already empty.")
            return
        if not messagebox.askyesno(
            "Clear activity log?",
            "Remove every in-memory entry and truncate the local log file?\n\n"
            "This cannot be undone.",
            parent=self,
        ):
            return
        self.app.logger.clear()
        self.app.logger.log("UI", "Activity log cleared.", status="info")
        self._signature = ()
        self._refresh(force=True)
        self.app.toast_message("Activity log cleared.")

    def export(self) -> None:
        entries = list(reversed(self._filtered()))
        if not entries:
            self.app.toast_message("No entries match the current filters.", kind="warning")
            return
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        choice = filedialog.asksaveasfilename(
            parent=self,
            title="Export activity log",
            defaultextension=".txt",
            initialfile=f"wifi-explorer-activity-{stamp}.txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if not choice:
            return
        target = Path(choice)
        if target.exists() and not messagebox.askyesno(
            "Overwrite file?",
            f"'{target.name}' already exists. Replace it with this log export?",
            parent=self,
        ):
            return
        try:
            count = self.app.logger.export(target, reversed(entries))
        except OSError as exc:
            self.app.logger.error(
                "UI", "Could not export the activity log.", detail=str(exc)
            )
            self.app.toast_message(f"Could not export the log: {exc}", kind="error")
            return
        self.app.logger.log(
            "UI",
            f"Activity log exported ({count:,} entries).",
            detail=str(target),
            status="success",
        )
        self.app.toast_message(f"Exported {count:,} entries to {target.name}.")
