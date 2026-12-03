"""Password Generator: offline candidate lists with estimate, preview and export.

The generator is a pure local component. This page only collects settings,
shows an upper-bound estimate and streams results to a text file through the
shared :class:`TaskRunner`; operators can cancel at any time.
"""

from __future__ import annotations

from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from config import MAX_GENERATOR_CANDIDATES, PREVIEW_LINES
from core.combination_generator import (
    CHARSET_CUSTOM,
    CHARSET_DIGITS,
    CHARSET_LOWERCASE,
    CHARSET_SYMBOLS,
    CHARSET_UPPERCASE,
    GeneratorSettings,
)
from ui import theme
from ui.views.base import BaseView
from ui.widgets import Badge, Card, ProgressRow
from utils.threading_utils import (
    KIND_CANCELLED,
    KIND_ERROR,
    KIND_PROGRESS,
    KIND_RESULT,
    KIND_STARTED,
    TaskEvent,
)
from utils.validators import ValidationError

_PREVIEW_KEY = "generator:preview"
_EXPORT_KEY = "generator:export"
_LARGE_EXPORT = 250_000
_MODE_RANGE = "Range"
_MODE_FIXED = "Fixed"


class GeneratorView(BaseView):
    key = "generator"
    title = "Password Generator"
    subtitle = "Build candidate lists and clean dictionaries entirely offline."
    icon = theme.NAV_ICONS["generator"]

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._exporting = False
        self._previewing = False
        self._last_export: Path | None = None
        self._export_target: Path | None = None
        self._build()
        self._apply_settings(app.services.generator)
        self._update_estimate()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=0, minsize=400)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.controls_card = Card(
            self,
            title="Candidate settings",
            subtitle="Generate WPA-style passphrases locally. Nothing is uploaded.",
            padding=18,
            fonts=self.fonts,
        )
        self.controls_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.controls_card.body.grid_rowconfigure(0, weight=1)

        scroll = ctk.CTkScrollableFrame(
            self.controls_card.body,
            fg_color=theme.TRANSPARENT,
            corner_radius=0,
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.HOVER,
        )
        scroll.grid(row=0, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)
        self.controls = scroll
        self._build_charsets()
        self._build_lengths()
        self._build_affixes()
        self._build_estimate()

        self.preview_card = Card(
            self,
            title="Candidate preview",
            subtitle=f"First {PREVIEW_LINES} values in generation order.",
            padding=18,
            fonts=self.fonts,
        )
        self.preview_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.preview_card.body.grid_rowconfigure(1, weight=1)
        self.preview_card.body.grid_columnconfigure(0, weight=1)

        self.export_progress = ProgressRow(
            self.preview_card.body,
            fonts=self.fonts,
            on_cancel=lambda: self.app.cancel_task(_EXPORT_KEY),
        )
        self.export_progress.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.export_progress.grid_remove()

        self.preview_box = ctk.CTkTextbox(
            self.preview_card.body,
            font=self.fonts.mono,
            fg_color=theme.BG,
            border_color=theme.BORDER,
            border_width=1,
            corner_radius=10,
            text_color=theme.MUTED,
            wrap="none",
            activate_scrollbars=True,
        )
        self.preview_box.grid(row=1, column=0, sticky="nsew")
        self.preview_box.insert(
            "1.0",
            "Select Preview to generate the first candidates.\n\n"
            "Candidates never leave this machine and are not written to activity logs.",
        )
        self.preview_box.configure(state="disabled")

        self.summary_label = ctk.CTkLabel(
            self.preview_card.body,
            text="",
            font=self.fonts.small,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self.summary_label.grid(row=2, column=0, sticky="ew", pady=(10, 0))

    def _section(self, title: str) -> ctk.CTkFrame:
        wrapper = ctk.CTkFrame(self.controls, fg_color=theme.TRANSPARENT)
        wrapper.grid(sticky="ew", pady=(0, 12))
        wrapper.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            wrapper,
            text=title.upper(),
            font=self.fonts.tiny_bold,
            text_color=theme.FAINT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 6))
        return wrapper

    def _build_charsets(self) -> None:
        section = self._section("Character sets")
        self.lower_var = ctk.BooleanVar(value=True)
        self.upper_var = ctk.BooleanVar(value=False)
        self.digits_var = ctk.BooleanVar(value=True)
        self.symbols_var = ctk.BooleanVar(value=False)
        self.custom_var = ctk.BooleanVar(value=False)

        options = (
            ("Lowercase  a–z", self.lower_var),
            ("Uppercase  A–Z", self.upper_var),
            ("Digits  0–9", self.digits_var),
            ("Symbols  !@#$…", self.symbols_var),
        )
        for row, (label, variable) in enumerate(options):
            self._checkbox(section, label, variable, row=row + 1)

        custom_row = len(options) + 1
        self._checkbox(section, "Custom characters", self.custom_var, row=custom_row)
        self.custom_entry = self._entry(
            section, placeholder="e.g. abcXYZ!?", row=custom_row, column=1
        )
        self.custom_entry.grid_configure(padx=(8, 0), sticky="ew")

        self.custom_var.trace_add("write", lambda *_a: self._toggle_custom())
        self._toggle_custom()

    def _build_lengths(self) -> None:
        section = self._section("Length and cap")

        mode_row = ctk.CTkFrame(section, fg_color=theme.TRANSPARENT)
        mode_row.grid(row=1, column=0, columnspan=2, sticky="ew")
        mode_row.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            mode_row, text="Mode", font=self.fonts.small, text_color=theme.MUTED, anchor="w"
        ).grid(row=0, column=0, sticky="w")
        self.mode_var = ctk.StringVar(value=_MODE_RANGE)
        self.mode_menu = ctk.CTkOptionMenu(
            mode_row,
            values=[_MODE_RANGE, _MODE_FIXED],
            variable=self.mode_var,
            command=lambda _value: self._update_estimate(),
            width=120,
            height=30,
            corner_radius=8,
            font=self.fonts.small,
            dropdown_font=self.fonts.small,
            fg_color=theme.RAISED,
            button_color=theme.BORDER,
            button_hover_color=theme.HOVER,
            text_color=theme.TEXT,
        )
        self.mode_menu.grid(row=0, column=1, sticky="e")

        self.min_var = ctk.StringVar(value="8")
        self.max_var = ctk.StringVar(value="10")
        self.cap_var = ctk.StringVar(value=str(MAX_GENERATOR_CANDIDATES))

        self.min_entry = self._labelled_entry(
            section, "Minimum length", self.min_var, row=2
        )
        self.max_entry = self._labelled_entry(
            section, "Maximum length", self.max_var, row=3
        )
        self.cap_entry = self._labelled_entry(
            section, "Safety cap (candidates)", self.cap_var, row=4
        )
        for variable in (self.min_var, self.max_var, self.cap_var):
            variable.trace_add("write", lambda *_a: self._update_estimate())

    def _build_affixes(self) -> None:
        section = self._section("Affixes and exclusions")
        self.prefix_var = ctk.StringVar(value="")
        self.suffix_var = ctk.StringVar(value="")
        self.exclude_var = ctk.StringVar(value="")
        self._labelled_entry(section, "Prefix", self.prefix_var, row=1)
        self._labelled_entry(section, "Suffix", self.suffix_var, row=2)
        self._labelled_entry(
            section,
            "Exclude characters",
            self.exclude_var,
            row=3,
            placeholder="Characters to remove from the alphabet",
        )
        for variable in (self.prefix_var, self.suffix_var, self.exclude_var):
            variable.trace_add("write", lambda *_a: self._update_estimate())

    def _build_estimate(self) -> None:
        section = self._section("Estimate and actions")
        box = ctk.CTkFrame(
            section,
            fg_color=theme.RAISED,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER,
        )
        box.grid(row=1, column=0, columnspan=2, sticky="ew")
        box.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(box, fg_color=theme.TRANSPARENT)
        header.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 0))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text="Upper-bound candidates",
            font=self.fonts.small,
            text_color=theme.MUTED,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.estimate_badge = Badge(header, text="—", kind="neutral", fonts=self.fonts)
        self.estimate_badge.grid(row=0, column=1, sticky="e")
        self.estimate_value = ctk.CTkLabel(
            box,
            text="—",
            font=self.fonts.stat_small,
            text_color=theme.TEXT,
            anchor="w",
        )
        self.estimate_value.grid(row=1, column=0, sticky="w", padx=12, pady=(2, 0))
        self.estimate_detail = ctk.CTkLabel(
            box,
            text=" ",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=330,
        )
        self.estimate_detail.grid(row=2, column=0, sticky="ew", padx=12, pady=(2, 10))

        actions = ctk.CTkFrame(section, fg_color=theme.TRANSPARENT)
        actions.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        actions.grid_columnconfigure(1, weight=1)

        self.preview_button = ctk.CTkButton(
            actions,
            text="Preview",
            command=self.preview,
            width=104,
            height=34,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.button,
        )
        self.preview_button.grid(row=0, column=0, sticky="w")
        self.export_button = ctk.CTkButton(
            actions,
            text="Export list…",
            command=self.export,
            width=128,
            height=34,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.button,
        )
        self.export_button.grid(row=0, column=1, sticky="e")

        self.action_status = ctk.CTkLabel(
            section,
            text=" ",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=330,
        )
        self.action_status.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    # ------------------------------------------------------------------ helpers
    def _checkbox(self, parent, text: str, variable, *, row: int) -> ctk.CTkCheckBox:
        checkbox = ctk.CTkCheckBox(
            parent,
            text=text,
            variable=variable,
            command=self._update_estimate,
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
        checkbox.grid(row=row, column=0, sticky="w", pady=2)
        return checkbox

    def _entry(
        self, parent, *, placeholder: str = "", row: int, column: int
    ) -> ctk.CTkEntry:
        entry = ctk.CTkEntry(
            parent,
            placeholder_text=placeholder,
            height=30,
            corner_radius=8,
            font=self.fonts.small,
            fg_color=theme.RAISED,
            border_color=theme.BORDER,
            text_color=theme.TEXT,
        )
        entry.grid(row=row, column=column, sticky="ew", pady=2)
        return entry

    def _labelled_entry(
        self,
        parent,
        label: str,
        variable,
        *,
        row: int,
        placeholder: str = "",
    ) -> ctk.CTkEntry:
        holder = ctk.CTkFrame(parent, fg_color=theme.TRANSPARENT)
        holder.grid(row=row, column=0, columnspan=2, sticky="ew", pady=3)
        holder.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            holder,
            text=label,
            font=self.fonts.small,
            text_color=theme.MUTED,
            anchor="w",
            width=140,
        ).grid(row=0, column=0, sticky="w")
        entry = ctk.CTkEntry(
            holder,
            textvariable=variable,
            placeholder_text=placeholder,
            height=30,
            corner_radius=8,
            font=self.fonts.small,
            fg_color=theme.RAISED,
            border_color=theme.BORDER,
            text_color=theme.TEXT,
        )
        entry.grid(row=0, column=1, sticky="ew")
        return entry

    def _toggle_custom(self) -> None:
        enabled = bool(self.custom_var.get())
        self.custom_entry.configure(state="normal" if enabled else "disabled")
        self._update_estimate()

    # ------------------------------------------------------------------ settings
    def _apply_settings(self, settings: GeneratorSettings) -> None:
        self.lower_var.set(CHARSET_LOWERCASE in settings.charsets)
        self.upper_var.set(CHARSET_UPPERCASE in settings.charsets)
        self.digits_var.set(CHARSET_DIGITS in settings.charsets)
        self.symbols_var.set(CHARSET_SYMBOLS in settings.charsets)
        self.custom_var.set(CHARSET_CUSTOM in settings.charsets)
        if settings.custom_charset:
            self.custom_entry.delete(0, "end")
            self.custom_entry.insert(0, settings.custom_charset)
        self.mode_var.set(_MODE_FIXED if settings.fixed_length else _MODE_RANGE)
        if settings.fixed_length:
            value = settings.fixed_length
            self.min_var.set(str(value))
            self.max_var.set(str(value))
        else:
            self.min_var.set(str(settings.min_length))
            self.max_var.set(str(settings.max_length))
        self.prefix_var.set(settings.prefix)
        self.suffix_var.set(settings.suffix)
        self.exclude_var.set(settings.exclude_chars)
        self.cap_var.set(str(min(settings.max_candidates, MAX_GENERATOR_CANDIDATES)))
        self._toggle_custom()

    def _collect_settings(self, *, silent: bool = False) -> GeneratorSettings | None:
        charsets: list[str] = []
        if self.lower_var.get():
            charsets.append(CHARSET_LOWERCASE)
        if self.upper_var.get():
            charsets.append(CHARSET_UPPERCASE)
        if self.digits_var.get():
            charsets.append(CHARSET_DIGITS)
        if self.symbols_var.get():
            charsets.append(CHARSET_SYMBOLS)
        if self.custom_var.get():
            charsets.append(CHARSET_CUSTOM)
        if not charsets:
            if not silent:
                self._status("Select at least one character set.", error=True)
            return None

        try:
            low = int(self.min_var.get().strip())
            high = int(self.max_var.get().strip())
            cap = int(self.cap_var.get().strip())
        except (TypeError, ValueError):
            if not silent:
                self._status("Length and cap values must be whole numbers.", error=True)
            return None

        fixed = low if self.mode_var.get() == _MODE_FIXED else None
        settings = GeneratorSettings(
            charsets=tuple(charsets),
            min_length=low,
            max_length=high if fixed is None else low,
            fixed_length=fixed,
            prefix=self.prefix_var.get(),
            suffix=self.suffix_var.get(),
            custom_charset=self.custom_entry.get(),
            exclude_chars=self.exclude_var.get(),
            max_candidates=cap,
        )
        try:
            return settings.validated()
        except ValidationError as exc:
            if not silent:
                self._status(str(exc), error=True)
            return None

    def _update_estimate(self) -> None:
        if not hasattr(self, "estimate_value"):
            return
        try:
            settings = self._collect_settings(silent=True)
        except Exception:
            return
        if settings is None:
            self.estimate_value.configure(text="—")
            self.estimate_badge.set("Invalid", "warning")
            return
        try:
            count = settings.estimate(cap=settings.max_candidates)
        except Exception:
            self.estimate_value.configure(text="—")
            self.estimate_badge.set("Error", "warning")
            return

        alphabet = len(settings.characters())
        lengths = settings.lengths()
        span = (
            str(lengths.start)
            if lengths.start == lengths.stop - 1
            else f"{lengths.start}–{lengths.stop - 1}"
        )
        over_cap = count > settings.max_candidates
        if over_cap:
            self.estimate_value.configure(text=f"{count:,}")
            self.estimate_badge.set("Above cap", "error")
            self.estimate_detail.configure(
                text=(
                    f"Alphabet {alphabet} characters · length {span}. This exceeds the "
                    f"{settings.max_candidates:,} candidate cap; narrow the settings or raise "
                    "the cap in Settings."
                ),
                text_color=theme.WARN,
            )
        else:
            self.estimate_value.configure(text=f"{count:,}")
            kind = "success" if count else "warning"
            self.estimate_badge.set("Ready" if count else "Empty", kind)
            self.estimate_detail.configure(
                text=(
                    f"Alphabet {alphabet} characters · length {span} · cap "
                    f"{settings.max_candidates:,}. Export streams to disk with progress and "
                    "cancel."
                ),
                text_color=theme.FAINT,
            )
        if not self._exporting:
            self.export_button.configure(state="disabled" if over_cap else "normal")

    def _status(self, message: str, *, error: bool = False) -> None:
        self.action_status.configure(
            text=message, text_color=theme.DANGER if error else theme.MUTED
        )
        if error:
            self.app.toast_message(message, kind="warning")

    def _set_buttons(self, *, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self.preview_button.configure(state=state)
        self.export_button.configure(state=state)

    # ------------------------------------------------------------------ actions
    def on_show(self) -> None:
        self.app.set_page_subtitle(self.subtitle)
        self._update_estimate()

    def on_shortcut(self, action: str) -> bool:
        if action == "export":
            self.export()
            return True
        return False

    def preview(self) -> None:
        if self._exporting or self._previewing:
            return
        settings = self._collect_settings()
        if settings is None:
            return
        self._previewing = True
        self.preview_button.configure(state="disabled")
        self._status("Generating the first candidates…")
        self.app.services.generator = settings

        def worker(context):
            context.progress("Generating preview…")
            return settings.preview(limit=PREVIEW_LINES, context=context)

        if not self.app.start_task(_PREVIEW_KEY, worker):
            self._previewing = False
            self.preview_button.configure(state="normal")

    def export(self) -> None:
        if self._exporting or self._previewing:
            return
        settings = self._collect_settings()
        if settings is None:
            return
        try:
            count = settings.estimate()
        except Exception as exc:
            self._status(f"Could not estimate this space: {exc}", error=True)
            return
        if count > settings.max_candidates:
            self._status(
                f"{count:,} candidates exceed the {settings.max_candidates:,} cap. "
                "Narrow the settings before exporting.",
                error=True,
            )
            return

        choice = filedialog.asksaveasfilename(
            parent=self,
            title="Export candidate list",
            defaultextension=".txt",
            initialfile="wifi-candidates.txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if not choice:
            return
        target = Path(choice)
        if target.exists() and not messagebox.askyesno(
            "Overwrite file?",
            f"'{target.name}' already exists. Replace it with the new candidate list?",
            parent=self,
        ):
            return
        if count >= _LARGE_EXPORT and self.app.settings.confirm_large_exports:
            if not messagebox.askyesno(
                "Large export",
                f"This will write about {count:,} candidates to '{target.name}'.\n\n"
                "Continue? You can cancel while it is running.",
                parent=self,
            ):
                return

        self._exporting = True
        self._export_target = target
        self._set_buttons(enabled=False)
        self._status(f"Exporting {count:,} candidates…")
        self.app.services.generator = settings

        def worker(context):
            return settings.export(target, context=context, overwrite=True)

        if not self.app.start_task(_EXPORT_KEY, worker):
            self._exporting = False
            self._set_buttons(enabled=True)

    # ------------------------------------------------------------------ events
    def handle_task_event(self, event: TaskEvent) -> None:
        if event.key == _PREVIEW_KEY:
            self._handle_preview_event(event)
        elif event.key == _EXPORT_KEY:
            self._handle_export_event(event)

    def _handle_preview_event(self, event: TaskEvent) -> None:
        if event.kind == KIND_RESULT:
            self._previewing = False
            self.preview_button.configure(state="normal")
            candidates = [str(item) for item in (event.payload or [])]
            self._render_preview(candidates)
            self._status(
                f"Previewed {len(candidates):,} candidate(s). Nothing was written to disk."
            )
            self.app.logger.log(
                "GENERATOR",
                f"Previewed {len(candidates):,} candidate(s).",
                status="info",
            )
        elif event.kind == KIND_ERROR:
            self._previewing = False
            self.preview_button.configure(state="normal")
            self._status(f"Preview failed: {event.error}", error=True)
            self.app.logger.error("GENERATOR", "Preview failed.", detail=event.error)
        elif event.kind == KIND_CANCELLED:
            self._previewing = False
            self.preview_button.configure(state="normal")
            self._status("Preview cancelled.")

    def _render_preview(self, candidates: list[str]) -> None:
        self.preview_box.configure(state="normal")
        self.preview_box.delete("1.0", "end")
        if not candidates:
            self.preview_box.insert("1.0", "No candidates were produced for these settings.")
            self.preview_box.configure(text_color=theme.WARN)
        else:
            self.preview_box.insert("1.0", "\n".join(candidates))
            self.preview_box.configure(text_color=theme.TEXT)
        self.preview_box.configure(state="disabled")

    def _handle_export_event(self, event: TaskEvent) -> None:
        if event.kind == KIND_STARTED:
            self.export_progress.begin(
                "Writing candidate list…",
                indeterminate=False,
                on_cancel=lambda: self.app.cancel_task(_EXPORT_KEY),
            )
        elif event.kind == KIND_PROGRESS:
            self.export_progress.update(
                event.message or "Writing candidates…",
                current=event.current,
                total=event.total,
            )
        elif event.kind == KIND_RESULT:
            self._exporting = False
            self._set_buttons(enabled=True)
            self._update_estimate()
            written = int(event.payload or 0)
            self.export_progress.finish(f"Wrote {written:,} candidate(s).")
            self.after(1600, self.export_progress.hide)
            target = getattr(self, "_export_target", None)
            self._last_export = target
            name = target.name if target is not None else "the selected file"
            self.summary_label.configure(
                text=f"Last export: {name} · {written:,} candidate(s) · {target.parent if target else ''}"
            )
            self._status(f"Exported {written:,} candidate(s).")
            self.app.logger.log(
                "GENERATOR",
                f"Exported {written:,} candidate(s) to a text file.",
                status="success",
            )
        elif event.kind == KIND_ERROR:
            self._exporting = False
            self._set_buttons(enabled=True)
            self._update_estimate()
            self.export_progress.fail(f"Export failed: {event.error}")
            self._status(f"Export failed: {event.error}", error=True)
            self.app.logger.error("GENERATOR", "Export failed.", detail=event.error)
        elif event.kind == KIND_CANCELLED:
            self._exporting = False
            self._set_buttons(enabled=True)
            self._update_estimate()
            self.export_progress.finish("Export cancelled. No partial file was kept.", kind="info")
            self.after(1200, self.export_progress.hide)
            self._status("Export cancelled.")
            self.app.logger.log("GENERATOR", "Export cancelled.", status="warning")
