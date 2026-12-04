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
from core.dictionary_manager import DictionaryResult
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
_DICT_INSPECT_KEY = "dictionary:inspect"
_DICT_CLEAN_KEY = "dictionary:clean"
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
        self._dict_path: Path | None = None
        self._dict_busy = False
        self._dict_output: Path | None = None
        self._build()
        self._apply_settings(app.services.generator)
        self._update_estimate()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        tabs = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        tabs.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        tabs.grid_columnconfigure(1, weight=1)

        self.tabs = ctk.CTkSegmentedButton(
            tabs,
            values=["Generator", "Dictionary"],
            command=self._switch_tab,
            font=self.fonts.small_bold,
            height=32,
            corner_radius=8,
            fg_color=theme.RAISED,
            selected_color=theme.ACCENT,
            selected_hover_color=theme.ACCENT_HOVER,
            unselected_color=theme.RAISED,
            unselected_hover_color=theme.HOVER,
            text_color=theme.TEXT,
        )
        self.tabs.grid(row=0, column=0, sticky="w")
        self.tabs.set("Generator")
        ctk.CTkLabel(
            tabs,
            text="Everything is generated, cleaned and written locally.",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="e",
        ).grid(row=0, column=1, sticky="e")

        self.generator_panel = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        self.generator_panel.grid(row=1, column=0, sticky="nsew")
        self.dictionary_panel = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        self.dictionary_panel.grid(row=1, column=0, sticky="nsew")
        self.dictionary_panel.grid_remove()

        self._build_generator(self.generator_panel)
        self._build_dictionary(self.dictionary_panel)

    def select_tab(self, value: str) -> None:
        target = "Dictionary" if value == "Dictionary" else "Generator"
        self.tabs.set(target)
        self._switch_tab(target)

    def _send_to_audit(self) -> None:
        """Open the audit view with the current generator settings as source."""
        self.app.open_audit_with_generator()

    def _switch_tab(self, value: str) -> None:
        if value == "Dictionary":
            self.generator_panel.grid_remove()
            self.dictionary_panel.grid()
        else:
            self.dictionary_panel.grid_remove()
            self.generator_panel.grid()
            self._update_estimate()

    def _build_generator(self, parent) -> None:
        parent.grid_columnconfigure(0, weight=0, minsize=400)
        parent.grid_columnconfigure(1, weight=1)
        parent.grid_rowconfigure(0, weight=1)

        self.controls_card = Card(
            parent,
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
            parent,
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

        footer = ctk.CTkFrame(self.preview_card.body, fg_color=theme.TRANSPARENT)
        footer.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        footer.grid_columnconfigure(0, weight=1)
        self.summary_label = ctk.CTkLabel(
            footer,
            text="",
            font=self.fonts.small,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=420,
        )
        self.summary_label.grid(row=0, column=0, sticky="ew")
        self.audit_list_button = ctk.CTkButton(
            footer,
            text="Use in Audit",
            command=self._send_to_audit,
            width=112,
            height=28,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        )
        self.audit_list_button.grid(row=0, column=1, padx=(10, 0), sticky="e")

    # ------------------------------------------------------------------ dictionary
    def _build_dictionary(self, parent) -> None:
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(1, weight=1)

        bar = Card(parent, padding=14, fonts=self.fonts)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        bar.body.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(
            bar.body,
            text="Choose file…",
            command=self.choose_dictionary,
            width=116,
            height=32,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
        ).grid(row=0, column=0, sticky="w")
        self.dict_path_label = ctk.CTkLabel(
            bar.body,
            text="No dictionary selected · .txt, .lst or .dict up to 200 MB",
            font=self.fonts.small,
            text_color=theme.MUTED,
            anchor="w",
        )
        self.dict_path_label.grid(row=0, column=1, sticky="ew", padx=(12, 12))

        filters = ctk.CTkFrame(bar.body, fg_color=theme.TRANSPARENT)
        filters.grid(row=0, column=2, sticky="e")
        self.dict_min_var = ctk.StringVar(value="1")
        self.dict_max_var = ctk.StringVar(value="256")
        self.dict_trim_var = ctk.BooleanVar(value=True)
        self._compact_entry(filters, "Min", self.dict_min_var).grid(
            row=0, column=0, padx=(0, 6)
        )
        self._compact_entry(filters, "Max", self.dict_max_var).grid(
            row=0, column=1, padx=(0, 10)
        )
        ctk.CTkCheckBox(
            filters,
            text="Trim",
            variable=self.dict_trim_var,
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
        ).grid(row=0, column=2, padx=(0, 10))

        self.dict_inspect_button = ctk.CTkButton(
            filters,
            text="Inspect",
            command=self.inspect_dictionary,
            width=84,
            height=30,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        )
        self.dict_inspect_button.grid(row=0, column=3, padx=(0, 6))
        self.dict_clean_button = ctk.CTkButton(
            filters,
            text="Clean & export…",
            command=self.clean_dictionary,
            width=124,
            height=30,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
            state="disabled",
        )
        self.dict_clean_button.grid(row=0, column=4, padx=(0, 6))
        self.dict_audit_button = ctk.CTkButton(
            filters,
            text="Use in Audit",
            command=self._send_dictionary_to_audit,
            width=102,
            height=30,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
            state="disabled",
        )
        self.dict_audit_button.grid(row=0, column=5)

        body = ctk.CTkFrame(parent, fg_color=theme.TRANSPARENT)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=0, minsize=330)
        body.grid_columnconfigure(1, weight=1)

        self.dict_stats_card = Card(
            body,
            title="Cleaning report",
            subtitle="Inspect first, then write a cleaned copy.",
            padding=16,
            fonts=self.fonts,
        )
        self.dict_stats_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.dict_stats_card.body.grid_columnconfigure(0, weight=1)
        self.dict_stats_card.body.grid_rowconfigure(1, weight=1)

        self.dict_progress = ProgressRow(
            self.dict_stats_card.body,
            fonts=self.fonts,
            on_cancel=lambda: self.app.cancel_task(
                _DICT_INSPECT_KEY if not self._dict_output else _DICT_CLEAN_KEY
            ),
        )
        self.dict_progress.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.dict_progress.grid_remove()

        self.dict_stats = ctk.CTkFrame(
            self.dict_stats_card.body, fg_color=theme.TRANSPARENT
        )
        self.dict_stats.grid(row=1, column=0, sticky="nsew")
        self.dict_stats.grid_columnconfigure(1, weight=1)
        self.dict_status = ctk.CTkLabel(
            self.dict_stats_card.body,
            text="Choose a dictionary file to see what would be kept or removed. "
            "Nothing is changed until you export.",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=300,
        )
        self.dict_status.grid(row=2, column=0, sticky="ew", pady=(10, 0))

        preview_card = Card(
            body,
            title="Dictionary preview",
            subtitle=f"First {PREVIEW_LINES} accepted entries after cleaning.",
            padding=16,
            fonts=self.fonts,
        )
        preview_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        preview_card.body.grid_rowconfigure(0, weight=1)
        self.dict_preview = ctk.CTkTextbox(
            preview_card.body,
            font=self.fonts.mono,
            fg_color=theme.BG,
            border_color=theme.BORDER,
            border_width=1,
            corner_radius=10,
            text_color=theme.MUTED,
            wrap="none",
            activate_scrollbars=True,
        )
        self.dict_preview.grid(row=0, column=0, sticky="nsew")
        self.dict_preview.insert(
            "1.0",
            "Preview appears here after Inspect or Clean & export.\n\n"
            "Blank lines, duplicates, control characters and out-of-range lengths are removed.",
        )
        self.dict_preview.configure(state="disabled")

        if not hasattr(self, "_dict_defaults_ready"):
            self._dict_defaults_ready = True

    def _compact_entry(self, parent, label: str, variable) -> ctk.CTkFrame:
        holder = ctk.CTkFrame(parent, fg_color=theme.TRANSPARENT)
        ctk.CTkLabel(
            holder, text=label, font=self.fonts.tiny, text_color=theme.FAINT
        ).grid(row=0, column=0, padx=(0, 4))
        ctk.CTkEntry(
            holder,
            textvariable=variable,
            width=46,
            height=28,
            corner_radius=7,
            font=self.fonts.small,
            fg_color=theme.RAISED,
            border_color=theme.BORDER,
            text_color=theme.TEXT,
        ).grid(row=0, column=1)
        return holder

    def choose_dictionary(self) -> None:
        if self._dict_busy:
            return
        choice = filedialog.askopenfilename(
            parent=self,
            title="Choose dictionary file",
            filetypes=[
                ("Dictionary files", "*.txt *.lst *.dict"),
                ("Text files", "*.txt"),
                ("All files", "*.*"),
            ],
        )
        if not choice:
            return
        self._dict_path = Path(choice)
        self._dict_output = None
        self.dict_path_label.configure(text=str(self._dict_path))
        self.dict_clean_button.configure(state="normal")
        self.dict_audit_button.configure(state="normal")
        self._render_dict_preview([])
        self._render_dict_stats(None)
        self.inspect_dictionary()

    def _send_dictionary_to_audit(self) -> None:
        """Open the audit view using the cleaned dictionary (or the source)."""
        path = self._dict_output if self._dict_output and self._dict_output.exists() else self._dict_path
        if path is None:
            self.app.toast_message("Choose a dictionary file first.", kind="warning")
            return
        self.app.open_audit_with_dictionary(Path(path))

    def _dictionary_filters(self) -> tuple[int, int, bool] | None:
        try:
            low = int(self.dict_min_var.get().strip())
            high = int(self.dict_max_var.get().strip())
        except (TypeError, ValueError):
            self.dict_status.configure(
                text="Length filters must be whole numbers.", text_color=theme.DANGER
            )
            return None
        if low < 1 or high < low:
            self.dict_status.configure(
                text="Use a minimum of at least 1 and a maximum no lower than the minimum.",
                text_color=theme.DANGER,
            )
            return None
        return low, high, bool(self.dict_trim_var.get())

    def _set_dict_buttons(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self.dict_inspect_button.configure(state=state)
        self.dict_clean_button.configure(
            state=state if self._dict_path is not None else "disabled"
        )
        self.dict_audit_button.configure(
            state=state if self._dict_path is not None else "disabled"
        )

    def inspect_dictionary(self) -> None:
        if self._dict_busy:
            return
        if self._dict_path is None:
            self.app.toast_message("Choose a dictionary file first.", kind="warning")
            return
        filters = self._dictionary_filters()
        if filters is None:
            return
        low, high, trim = filters
        path = self._dict_path

        self._dict_busy = True
        self._dict_output = None
        self._set_dict_buttons(enabled=False)
        self.dict_progress.begin(
            "Inspecting dictionary…",
            indeterminate=True,
            on_cancel=lambda: self.app.cancel_task(_DICT_INSPECT_KEY),
        )
        self.dict_status.configure(
            text="Reading and validating entries without writing anything.",
            text_color=theme.MUTED,
        )

        def worker(context):
            return self.app.services.dictionary.inspect(
                path,
                context=context,
                preview_limit=PREVIEW_LINES,
                min_length=low,
                max_length=high,
                trim=trim,
            )

        if not self.app.start_task(_DICT_INSPECT_KEY, worker):
            self._dict_busy = False
            self._set_dict_buttons(enabled=True)

    def clean_dictionary(self) -> None:
        if self._dict_busy:
            return
        if self._dict_path is None:
            self.app.toast_message("Choose a dictionary file first.", kind="warning")
            return
        filters = self._dictionary_filters()
        if filters is None:
            return
        low, high, trim = filters
        source = self._dict_path

        choice = filedialog.asksaveasfilename(
            parent=self,
            title="Save cleaned dictionary",
            defaultextension=".txt",
            initialfile=f"{source.stem}-clean.txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if not choice:
            return
        target = Path(choice)
        if target.exists() and not messagebox.askyesno(
            "Overwrite file?",
            f"'{target.name}' already exists. Replace it with the cleaned dictionary?",
            parent=self,
        ):
            return

        self._dict_busy = True
        self._dict_output = target
        self._set_dict_buttons(enabled=False)
        self.dict_progress.begin(
            "Cleaning and writing dictionary…",
            indeterminate=True,
            on_cancel=lambda: self.app.cancel_task(_DICT_CLEAN_KEY),
        )
        self.dict_status.configure(
            text=f"Writing a cleaned copy to {target.name}.", text_color=theme.MUTED
        )

        def worker(context):
            return self.app.services.dictionary.clean(
                source,
                target,
                context=context,
                overwrite=True,
                preview_limit=PREVIEW_LINES,
                min_length=low,
                max_length=high,
                trim=trim,
            )

        if not self.app.start_task(_DICT_CLEAN_KEY, worker):
            self._dict_busy = False
            self._set_dict_buttons(enabled=True)

    def _handle_dictionary_event(self, event: TaskEvent) -> None:
        if event.kind == KIND_PROGRESS:
            self.dict_progress.update(event.message or "Working…")
            return
        if event.kind == KIND_STARTED:
            return
        self._dict_busy = False
        self._set_dict_buttons(enabled=True)

        if event.kind == KIND_RESULT:
            result = event.payload
            if not isinstance(result, DictionaryResult):
                self.dict_progress.fail("The dictionary service returned an unexpected result.")
                return
            self._render_dict_stats(result)
            self._render_dict_preview(result.preview)
            self.dict_progress.finish(result.stats.summary)
            self.after(2200, self.dict_progress.hide)
            if result.output_path is not None:
                self.dict_status.configure(
                    text=f"Cleaned copy written to {result.output_path}.",
                    text_color=theme.SUCCESS,
                )
                self.app.logger.log(
                    "DICTIONARY",
                    f"Cleaned dictionary · {result.stats.accepted:,} kept, "
                    f"{result.stats.removed:,} removed.",
                    status="success",
                )
            else:
                self.dict_status.configure(
                    text="Inspection complete. Nothing was written; export when you are ready.",
                    text_color=theme.MUTED,
                )
                self.app.logger.log(
                    "DICTIONARY",
                    f"Inspected dictionary · {result.stats.accepted:,} valid entries.",
                    status="info",
                )
        elif event.kind == KIND_ERROR:
            self._dict_output = None
            self.dict_progress.fail(f"Dictionary operation failed: {event.error}")
            self.dict_status.configure(
                text=f"Dictionary operation failed: {event.error}",
                text_color=theme.DANGER,
            )
            self.app.toast_message("Dictionary operation failed.", kind="error")
            self.app.logger.error(
                "DICTIONARY", "Dictionary operation failed.", detail=event.error
            )
        elif event.kind == KIND_CANCELLED:
            self._dict_output = None
            self.dict_progress.finish("Dictionary operation cancelled.", kind="info")
            self.after(1200, self.dict_progress.hide)
            self.dict_status.configure(
                text="Cancelled. No partial output file was kept.", text_color=theme.MUTED
            )

    def _render_dict_stats(self, result: DictionaryResult | None) -> None:
        for child in self.dict_stats.winfo_children():
            child.destroy()
        if result is None:
            ctk.CTkLabel(
                self.dict_stats,
                text="No report yet. Choose a file and select Inspect.",
                font=self.fonts.small,
                text_color=theme.MUTED,
                anchor="w",
                justify="left",
                wraplength=290,
            ).grid(row=0, column=0, columnspan=2, sticky="w")
            return
        stats = result.stats
        rows = (
            ("Total lines", f"{stats.total_lines:,}"),
            ("Kept", f"{stats.accepted:,}"),
            ("Duplicates", f"{stats.duplicates_removed:,}"),
            ("Blank", f"{stats.blank_removed:,}"),
            ("Invalid", f"{stats.invalid_removed:,}"),
            ("Too short", f"{stats.too_short_removed:,}"),
            ("Too long", f"{stats.too_long_removed:,}"),
            ("Encoding", stats.encoding),
        )
        for row, (label, value) in enumerate(rows):
            ctk.CTkLabel(
                self.dict_stats,
                text=label,
                font=self.fonts.small,
                text_color=theme.FAINT,
                anchor="w",
            ).grid(row=row, column=0, sticky="w", pady=2)
            color = theme.SUCCESS if label == "Kept" else theme.TEXT
            ctk.CTkLabel(
                self.dict_stats,
                text=value,
                font=self.fonts.small_bold,
                text_color=color,
                anchor="e",
            ).grid(row=row, column=1, sticky="e", pady=2)

    def _render_dict_preview(self, entries: list[str]) -> None:
        self.dict_preview.configure(state="normal")
        self.dict_preview.delete("1.0", "end")
        if not entries:
            self.dict_preview.insert("1.0", "No accepted entries to preview.")
            self.dict_preview.configure(text_color=theme.MUTED)
        else:
            self.dict_preview.insert("1.0", "\n".join(entries))
            self.dict_preview.configure(text_color=theme.TEXT)
        self.dict_preview.configure(state="disabled")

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
        if self._generator_tab_active():
            self._update_estimate()

    def on_shortcut(self, action: str) -> bool:
        if action == "export" and self._generator_tab_active():
            self.export()
            return True
        return False

    def _generator_tab_active(self) -> bool:
        try:
            return self.tabs.get() != "Dictionary"
        except Exception:
            return True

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
        elif event.key in (_DICT_INSPECT_KEY, _DICT_CLEAN_KEY):
            self._handle_dictionary_event(event)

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
