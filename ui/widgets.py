"""Reusable CustomTkinter building blocks.

Views compose these instead of re-implementing card chrome, status badges,
toasts, progress rows and dark tables. Nothing here performs I/O or holds a
credential.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from tkinter import ttk

import customtkinter as ctk

from ui import theme
from ui.theme import Fonts, build_fonts


def _fonts(widget, fonts: Fonts | None) -> Fonts:
    return fonts or build_fonts(widget)


def _bind_tree(widget, sequence: str, callback) -> None:
    widget.bind(sequence, callback)
    for child in widget.winfo_children():
        _bind_tree(child, sequence, callback)


class Card(ctk.CTkFrame):
    """Bordered surface with optional title/subtitle and a content area."""

    def __init__(
        self,
        master,
        *,
        title: str = "",
        subtitle: str = "",
        padding: int = theme.CARD_PADDING,
        interactive: bool = False,
        fonts: Fonts | None = None,
        **kwargs,
    ) -> None:
        kwargs.setdefault("fg_color", theme.SURFACE)
        kwargs.setdefault("border_color", theme.BORDER)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("corner_radius", theme.CARD_RADIUS)
        super().__init__(master, **kwargs)
        self._fonts = _fonts(self, fonts)
        self._padding = padding
        self._interactive = interactive
        self.grid_columnconfigure(0, weight=1)
        row = 0
        if title:
            header = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
            header.grid(row=row, column=0, sticky="ew", padx=padding, pady=(padding, 0))
            header.grid_columnconfigure(0, weight=1)
            self.title_label = ctk.CTkLabel(
                header,
                text=title,
                font=self._fonts.h3,
                text_color=theme.TEXT,
                anchor="w",
            )
            self.title_label.grid(row=0, column=0, sticky="w")
            self.header_actions = ctk.CTkFrame(header, fg_color=theme.TRANSPARENT)
            self.header_actions.grid(row=0, column=1, sticky="e")
            row += 1
            if subtitle:
                self.subtitle_label = ctk.CTkLabel(
                    self,
                    text=subtitle,
                    font=self._fonts.small,
                    text_color=theme.MUTED,
                    anchor="w",
                    justify="left",
                    wraplength=560,
                )
                self.subtitle_label.grid(
                    row=row, column=0, sticky="ew", padx=padding, pady=(4, 0)
                )
                row += 1
        else:
            self.title_label = None
            self.subtitle_label = None
            self.header_actions = None

        self.body = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        self.body.grid(row=row, column=0, sticky="nsew", padx=padding, pady=padding)
        self.body.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(row, weight=1)

        if interactive:
            self.configure(cursor="hand2")
            self._bind_hover()

    def add_action(self, text: str, command: Callable[[], None], **kwargs) -> ctk.CTkButton:
        target = self.header_actions or self.body
        kwargs.setdefault("fg_color", theme.ACCENT)
        kwargs.setdefault("hover_color", theme.ACCENT_HOVER)
        kwargs.setdefault("text_color", theme.WHITE)
        kwargs.setdefault("font", self._fonts.small_bold)
        kwargs.setdefault("height", 28)
        kwargs.setdefault("corner_radius", 8)
        button = ctk.CTkButton(target, text=text, command=command, **kwargs)
        if self.header_actions is not None:
            button.grid(row=0, column=0, padx=(8, 0))
        else:
            button.pack(anchor="e")
        return button

    def bind_click(self, callback: Callable[[object], None]) -> None:
        """Bind a click to the card and every child currently in it."""
        handler = lambda _event: callback(self)  # noqa: E731
        _bind_tree(self, "<Button-1>", handler)

    def _bind_hover(self) -> None:
        self.bind("<Enter>", lambda _e: self.configure(fg_color=theme.RAISED))
        self.bind("<Leave>", lambda _e: self.configure(fg_color=theme.SURFACE))


class StatCard(Card):
    """Compact metric tile used by the dashboard."""

    def __init__(
        self,
        master,
        *,
        caption: str,
        value: str = "—",
        detail: str = "",
        icon: str = "",
        accent: str = theme.ACCENT,
        fonts: Fonts | None = None,
        **kwargs,
    ) -> None:
        super().__init__(master, padding=18, fonts=fonts, **kwargs)
        self._accent = accent
        self.grid_propagate(True)
        self.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(self.body, fg_color=theme.TRANSPARENT)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        self.caption_label = ctk.CTkLabel(
            top,
            text=caption.upper(),
            font=self._fonts.small_bold,
            text_color=theme.MUTED,
            anchor="w",
        )
        self.caption_label.grid(row=0, column=0, sticky="w")
        self.icon_label = ctk.CTkLabel(
            top,
            text=icon or " ",
            font=(self._fonts.icon_family, 16),
            text_color=accent,
            width=20,
        )
        self.icon_label.grid(row=0, column=1, sticky="e")

        self.value_label = ctk.CTkLabel(
            self.body,
            text=value,
            font=self._fonts.stat,
            text_color=theme.TEXT,
            anchor="w",
        )
        self.value_label.grid(row=1, column=0, sticky="w", pady=(8, 2))

        self.detail_label = ctk.CTkLabel(
            self.body,
            text=detail or " ",
            font=self._fonts.small,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=240,
        )
        self.detail_label.grid(row=2, column=0, sticky="ew")

        self._bar = ctk.CTkFrame(
            self.body, height=2, corner_radius=1, fg_color=accent
        )
        self._bar.grid(row=3, column=0, sticky="ew", pady=(12, 0))

    def set_value(self, value: str, detail: str | None = None) -> None:
        self.value_label.configure(text=str(value))
        if detail is not None:
            self.detail_label.configure(text=detail or " ")

    def set_accent(self, color: str) -> None:
        self._accent = color
        self.icon_label.configure(text_color=color)
        self._bar.configure(fg_color=color)


class NavButton(ctk.CTkFrame):
    """Sidebar item with an active indicator, icon and hover state."""

    def __init__(
        self,
        master,
        *,
        icon: str,
        text: str,
        command: Callable[[], None],
        fonts: Fonts | None = None,
        **kwargs,
    ) -> None:
        kwargs.setdefault("fg_color", theme.TRANSPARENT)
        kwargs.setdefault("corner_radius", 8)
        kwargs.setdefault("height", 42)
        super().__init__(master, **kwargs)
        self._fonts = _fonts(self, fonts)
        self._command = command
        self._active = False
        self.grid_propagate(False)
        self.grid_columnconfigure(2, weight=1)

        self._indicator = ctk.CTkFrame(
            self, width=3, height=20, corner_radius=2, fg_color=theme.TRANSPARENT
        )
        self._indicator.grid(row=0, column=0, padx=(0, 10), pady=11)
        self._icon = ctk.CTkLabel(
            self,
            text=icon,
            font=self._fonts.icon,
            text_color=theme.MUTED,
            width=24,
        )
        self._icon.grid(row=0, column=1, padx=(0, 10))
        self._label = ctk.CTkLabel(
            self,
            text=text,
            font=self._fonts.nav,
            text_color=theme.MUTED,
            anchor="w",
        )
        self._label.grid(row=0, column=2, sticky="w")

        for widget in (self, self._indicator, self._icon, self._label):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda _e: self._command())
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

    @property
    def active(self) -> bool:
        return self._active

    def set_active(self, active: bool) -> None:
        self._active = active
        if active:
            self.configure(fg_color=theme.ACCENT_SOFT)
            self._indicator.configure(fg_color=theme.ACCENT)
            self._icon.configure(text_color=theme.ACCENT)
            self._label.configure(text_color=theme.TEXT, font=self._fonts.body_bold)
        else:
            self.configure(fg_color=theme.TRANSPARENT)
            self._indicator.configure(fg_color=theme.TRANSPARENT)
            self._icon.configure(text_color=theme.MUTED)
            self._label.configure(text_color=theme.MUTED, font=self._fonts.nav)

    def _on_enter(self, _event=None) -> None:
        if not self._active:
            self.configure(fg_color=theme.RAISED)
            self._icon.configure(text_color=theme.TEXT)
            self._label.configure(text_color=theme.TEXT)

    def _on_leave(self, _event=None) -> None:
        if not self._active:
            self.configure(fg_color=theme.TRANSPARENT)
            self._icon.configure(text_color=theme.MUTED)
            self._label.configure(text_color=theme.MUTED)


class Badge(ctk.CTkFrame):
    """Small rounded status pill with an optional dot."""

    def __init__(
        self,
        master,
        *,
        text: str = "",
        kind: str = "neutral",
        dot: bool = False,
        fonts: Fonts | None = None,
        **kwargs,
    ) -> None:
        bg, fg = theme.status_colors(kind)
        kwargs.setdefault("fg_color", bg)
        kwargs.setdefault("corner_radius", 9)
        super().__init__(master, **kwargs)
        self._fonts = _fonts(self, fonts)
        self._has_dot = dot
        self._dot = None
        column = 0
        if dot:
            self._dot = ctk.CTkFrame(
                self, width=6, height=6, corner_radius=3, fg_color=fg
            )
            self._dot.grid(row=0, column=0, padx=(8, 0), pady=0)
            column = 1
        self._label = ctk.CTkLabel(
            self,
            text=text,
            font=self._fonts.small_bold,
            text_color=fg,
            height=20,
        )
        self._label.grid(row=0, column=column, padx=(7 if dot else 9, 9), pady=3)
        self._kind = kind

    @property
    def text(self) -> str:
        return self._label.cget("text")

    def set(self, text: str, kind: str | None = None) -> None:
        if kind:
            self._kind = kind
            bg, fg = theme.status_colors(kind)
            self.configure(fg_color=bg)
            self._label.configure(text_color=fg)
            if self._dot is not None:
                self._dot.configure(fg_color=fg)
        self._label.configure(text=text)

    def bind_click(self, callback: Callable[[], None]) -> None:
        for widget in (self, self._label, self._dot):
            if widget is None:
                continue
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda _event: callback())


class Toast(ctk.CTkFrame):
    """Transient bottom-right notification; never blocks the UI."""

    def __init__(self, master, *, fonts: Fonts | None = None) -> None:
        super().__init__(
            master,
            fg_color=theme.RAISED,
            border_color=theme.BORDER,
            border_width=1,
            corner_radius=10,
        )
        self._fonts = _fonts(self, fonts)
        self.grid_columnconfigure(1, weight=1)
        self._dot = ctk.CTkLabel(
            self, text="●", font=self._fonts.icon_small, text_color=theme.CYAN
        )
        self._dot.grid(row=0, column=0, padx=(14, 0), pady=10)
        self._message = ctk.CTkLabel(
            self,
            text="",
            font=self._fonts.small,
            text_color=theme.TEXT,
            justify="left",
            anchor="w",
            wraplength=360,
        )
        self._message.grid(row=0, column=1, padx=(8, 6), pady=10, sticky="w")
        self._close = ctk.CTkButton(
            self,
            text="✕",
            width=24,
            height=24,
            corner_radius=6,
            fg_color=theme.TRANSPARENT,
            hover_color=theme.HOVER,
            text_color=theme.MUTED,
            font=self._fonts.small_bold,
            command=self.hide,
        )
        self._close.grid(row=0, column=2, padx=(0, 8))
        self._timer: str | None = None
        self._visible = False

    def show(self, message: str, *, kind: str = "info", duration_ms: int = 4500) -> None:
        _bg, fg = theme.status_colors(kind)
        self._dot.configure(text_color=fg)
        self._message.configure(text=message)
        self.configure(border_color=fg)
        self.place(relx=1.0, rely=1.0, x=-24, y=-52, anchor="se")
        self.lift()
        self._visible = True
        if self._timer is not None:
            try:
                self.after_cancel(self._timer)
            except Exception:
                pass
        if duration_ms > 0:
            self._timer = self.after(duration_ms, self.hide)

    def hide(self) -> None:
        if self._timer is not None:
            try:
                self.after_cancel(self._timer)
            except Exception:
                pass
            self._timer = None
        if self._visible:
            self.place_forget()
            self._visible = False

    @property
    def visible(self) -> bool:
        return self._visible


class EmptyState(ctk.CTkFrame):
    """Friendly placeholder shown in empty tables, lists and pages."""

    def __init__(
        self,
        master,
        *,
        icon: str = "\uE946",
        title: str = "Nothing here yet",
        description: str = "",
        action_text: str = "",
        action: Callable[[], None] | None = None,
        fonts: Fonts | None = None,
        **kwargs,
    ) -> None:
        kwargs.setdefault("fg_color", theme.TRANSPARENT)
        super().__init__(master, **kwargs)
        self._fonts = _fonts(self, fonts)
        self.grid_columnconfigure(0, weight=1)
        self._icon = ctk.CTkLabel(
            self,
            text=icon,
            font=(self._fonts.icon_family, 34),
            text_color=theme.FAINT,
        )
        self._icon.grid(row=0, column=0, pady=(0, 10))
        self._title = ctk.CTkLabel(
            self,
            text=title,
            font=self._fonts.h3,
            text_color=theme.TEXT,
        )
        self._title.grid(row=1, column=0)
        self._description = ctk.CTkLabel(
            self,
            text=description,
            font=self._fonts.body,
            text_color=theme.MUTED,
            justify="center",
            wraplength=460,
        )
        self._description.grid(row=2, column=0, pady=(6, 0))
        self._button = ctk.CTkButton(
            self,
            text=action_text,
            command=action or (lambda: None),
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self._fonts.button,
            height=34,
            corner_radius=8,
        )
        if action_text:
            self._button.grid(row=3, column=0, pady=(18, 0))

    def configure_copy(
        self,
        *,
        icon: str | None = None,
        title: str | None = None,
        description: str | None = None,
    ) -> None:
        if icon is not None:
            self._icon.configure(text=icon)
        if title is not None:
            self._title.configure(text=title)
        if description is not None:
            self._description.configure(text=description)


class ProgressRow(ctk.CTkFrame):
    """Inline progress bar with a message, percentage and cancel button."""

    def __init__(
        self,
        master,
        *,
        fonts: Fonts | None = None,
        on_cancel: Callable[[], None] | None = None,
        **kwargs,
    ) -> None:
        kwargs.setdefault("fg_color", theme.TRANSPARENT)
        super().__init__(master, **kwargs)
        self._fonts = _fonts(self, fonts)
        self._on_cancel = on_cancel
        self._indeterminate = False
        self._auto_hide = 0
        self.grid_columnconfigure(0, weight=1)

        self.message_label = ctk.CTkLabel(
            self,
            text="",
            font=self._fonts.small,
            text_color=theme.MUTED,
            anchor="w",
        )
        self.message_label.grid(row=0, column=0, sticky="w")
        self.percent_label = ctk.CTkLabel(
            self,
            text="",
            font=self._fonts.small_bold,
            text_color=theme.MUTED,
            width=48,
            anchor="e",
        )
        self.percent_label.grid(row=0, column=1, sticky="e", padx=(8, 8))
        self.cancel_button = ctk.CTkButton(
            self,
            text="Cancel",
            command=self._cancel,
            width=74,
            height=26,
            corner_radius=7,
            fg_color=theme.RAISED,
            hover_color=theme.DANGER_BG,
            text_color=theme.TEXT,
            font=self._fonts.small_bold,
        )
        self.cancel_button.grid(row=0, column=2, sticky="e")
        self.bar = ctk.CTkProgressBar(
            self,
            height=8,
            corner_radius=4,
            fg_color=theme.SURFACE,
            progress_color=theme.ACCENT,
            mode="determinate",
        )
        self.bar.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(7, 0))
        self.bar.set(0)
        self._visible = False

    def begin(
        self,
        message: str = "Working…",
        *,
        indeterminate: bool = False,
        cancellable: bool = True,
        on_cancel: Callable[[], None] | None = None,
        auto_hide_ms: int = 0,
    ) -> None:
        if on_cancel is not None:
            self._on_cancel = on_cancel
        self._indeterminate = indeterminate
        self._auto_hide = auto_hide_ms
        self.message_label.configure(text=message, text_color=theme.MUTED)
        self.percent_label.configure(text="")
        self.cancel_button.configure(state="normal", text="Cancel")
        self.bar.configure(progress_color=theme.ACCENT)
        self.bar.set(0)
        if indeterminate:
            self.bar.configure(mode="indeterminate")
            self.bar.start(14)
        else:
            self.bar.configure(mode="determinate")
            self.bar.stop()
        if cancellable:
            self.cancel_button.grid()
        else:
            self.cancel_button.grid_remove()
        if not self._visible:
            self.grid()
            self._visible = True

    def update(
        self,
        message: str | None = None,
        *,
        current: int | None = None,
        total: int | None = None,
    ) -> None:
        if message is not None:
            self.message_label.configure(text=str(message))
        if total is not None and total > 0 and current is not None:
            fraction = max(0.0, min(1.0, float(current) / float(total)))
            if self._indeterminate:
                self.bar.configure(mode="determinate")
                self.bar.stop()
                self._indeterminate = False
            self.bar.set(fraction)
            self.percent_label.configure(text=f"{fraction * 100:.0f}%")

    def finish(self, message: str = "Done.", *, kind: str = "success") -> None:
        self.bar.stop()
        self.bar.configure(mode="determinate")
        if kind in ("success", "done"):
            self.bar.set(1)
            self.bar.configure(progress_color=theme.SUCCESS)
            self.percent_label.configure(text="100%", text_color=theme.SUCCESS)
        elif kind in ("error", "danger"):
            self.bar.configure(progress_color=theme.DANGER)
            self.percent_label.configure(text="", text_color=theme.DANGER)
        else:
            self.percent_label.configure(text="")
        self.message_label.configure(text=message, text_color=theme.MUTED)
        self.cancel_button.grid_remove()
        if self._auto_hide:
            self.after(self._auto_hide, self.hide)

    def fail(self, message: str = "Something went wrong.") -> None:
        self.finish(message, kind="error")

    def cancel(self) -> None:
        self._cancel()

    def hide(self) -> None:
        self.bar.stop()
        if self._visible:
            self.grid_remove()
            self._visible = False

    @property
    def visible(self) -> bool:
        return self._visible

    def _cancel(self) -> None:
        self.cancel_button.configure(state="disabled", text="Cancelling…")
        self.message_label.configure(text="Cancelling…")
        if self._on_cancel is not None:
            try:
                self._on_cancel()
            except Exception:
                pass


# --------------------------------------------------------------------------- tables
@dataclass(frozen=True)
class TableColumn:
    key: str
    heading: str
    width: int = 120
    anchor: str = "w"
    stretch: bool = True


class DataTable(ctk.CTkFrame):
    """Dark ttk.Treeview with zebra rows, sortable headings and an empty state.

    ``rows`` are dictionaries keyed by ``TableColumn.key``. Optional keys:
    ``_iid`` (stable id) and ``_tag`` (extra style tag such as ``connected``).
    """

    def __init__(
        self,
        master,
        columns: Sequence[TableColumn],
        *,
        height: int = 12,
        empty_text: str = "No rows to show.",
        fonts: Fonts | None = None,
        **kwargs,
    ) -> None:
        kwargs.setdefault("fg_color", theme.TRANSPARENT)
        kwargs.setdefault("corner_radius", 0)
        super().__init__(master, **kwargs)
        self._fonts = _fonts(self, fonts)
        self._columns = list(columns)
        self._rows: list[dict] = []
        self._sort_key: str | None = None
        self._sort_reverse = False
        self._suppress_select = False
        self._select_callback: Callable[[dict | None], None] | None = None
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.tree = ttk.Treeview(
            self,
            columns=[column.key for column in self._columns],
            show="headings",
            selectmode="browse",
            height=height,
        )
        for column in self._columns:
            self.tree.column(
                column.key,
                width=column.width,
                minwidth=min(60, column.width),
                anchor=column.anchor,
                stretch=column.stretch,
            )
            self.tree.heading(column.key, text=column.heading, anchor=column.anchor)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self._scroll = ttk.Scrollbar(
            self, orient="vertical", command=self.tree.yview, style="Vertical.TScrollbar"
        )
        self._scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=self._scroll.set)

        self.tree.tag_configure("odd", background=theme.SURFACE)
        self.tree.tag_configure("even", background="#0F1929")
        self.tree.tag_configure("connected", foreground=theme.CYAN)
        self.tree.tag_configure("weak", foreground=theme.WARN)
        self.tree.tag_configure("muted", foreground=theme.MUTED)
        self.tree.tag_configure("error", foreground=theme.DANGER)
        self.tree.tag_configure("success", foreground=theme.SUCCESS)

        self._empty = ctk.CTkLabel(
            self,
            text=empty_text,
            font=self._fonts.small,
            text_color=theme.MUTED,
            fg_color=theme.TRANSPARENT,
        )
        self._empty.place(relx=0.5, rely=0.5, anchor="center")
        self._empty_text = empty_text

        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        for column in self._columns:
            self.tree.heading(
                column.key,
                command=lambda key=column.key: self.sort_by(key),
            )

    # ------------------------------------------------------------------ data
    def set_rows(self, rows: Sequence[dict]) -> None:
        self._rows = [dict(row) for row in rows]
        self._render()

    def clear(self) -> None:
        self._rows = []
        self._render()

    def set_empty_text(self, text: str) -> None:
        self._empty_text = text
        self._empty.configure(text=text)

    @property
    def rows(self) -> list[dict]:
        return [dict(row) for row in self._rows]

    def selected_row(self) -> dict | None:
        selection = self.tree.selection()
        if not selection:
            return None
        iid = selection[0]
        return next((row for row in self._rows if str(row.get("_iid")) == iid), None)

    def on_select(self, callback: Callable[[dict | None], None]) -> None:
        self._select_callback = callback

    def sort_by(self, key: str) -> None:
        if self._sort_key == key:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_key = key
            self._sort_reverse = False
        self._render()

    # ------------------------------------------------------------------ render
    def _render(self) -> None:
        self._suppress_select = True
        self.tree.delete(*self.tree.get_children())
        rows = list(self._rows)
        if self._sort_key:
            rows.sort(
                key=lambda row: self._sort_value(row.get(self._sort_key)),
                reverse=self._sort_reverse,
            )
        for index, row in enumerate(rows):
            iid = str(row.get("_iid", index))
            if self.tree.exists(iid):
                iid = f"{iid}-{index}"
            tags = ["odd" if index % 2 else "even"]
            extra = row.get("_tag")
            if extra:
                tags.extend(str(extra).split())
            values = []
            for column in self._columns:
                value = row.get(column.key, "")
                values.append("" if value is None else str(value))
            self.tree.insert("", "end", iid=iid, values=values, tags=tuple(tags))
        self._suppress_select = False
        self._update_headings()
        if rows:
            self._empty.place_forget()
        else:
            self._empty.configure(text=self._empty_text)
            self._empty.place(relx=0.5, rely=0.5, anchor="center")

    def _update_headings(self) -> None:
        for column in self._columns:
            arrow = ""
            if column.key == self._sort_key:
                arrow = " ▼" if self._sort_reverse else " ▲"
            self.tree.heading(column.key, text=f"{column.heading}{arrow}")

    @staticmethod
    def _sort_value(value):
        if value is None or value == "":
            return (1, "")
        text = str(value)
        try:
            return (0, float(text.replace("%", "").replace(",", "")))
        except ValueError:
            return (0, text.casefold())

    def _on_select(self, _event=None) -> None:
        if self._suppress_select or self._select_callback is None:
            return
        self._select_callback(self.selected_row())
