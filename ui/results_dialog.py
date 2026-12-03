"""Modal audit report window with a masked, reveal-on-demand credential.

The dialog only reads an :class:`AuditReport`. It never runs a task, never touches
the WLAN backend and never writes the verified candidate anywhere. Revealing and
copying are explicit actions; the label is re-masked when the window closes.
"""

from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from core.models import AuditReport, AuditStatus
from ui import theme
from ui.widgets import Badge, Card
from utils.security import Secret

_STATUS_KIND = {
    AuditStatus.COMPLETED: "info",
    AuditStatus.VERIFIED: "success",
    AuditStatus.NOT_VERIFIED: "warning",
    AuditStatus.CANCELLED: "neutral",
    AuditStatus.FAILED: "error",
    AuditStatus.REFUSED: "warning",
}

_MASK = "•" * 12


class AuditResultsDialog(ctk.CTkToplevel):
    """Read-only report window opened from the audit page."""

    def __init__(
        self,
        master,
        app,
        report: AuditReport,
        *,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master)
        self.app = app
        self.report = report
        self._secret: Secret | None = report.verified_password
        self._on_close = on_close
        self._revealed = False
        self._closed = False
        self.fonts = app.fonts

        self.title("Audit report")
        self.configure(fg_color=theme.BG)
        self.minsize(640, 540)
        self.geometry("720x680")
        self.transient(master.winfo_toplevel())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _event: self.close())

        self._build()
        self.after(30, self._activate)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        header.grid(row=0, column=0, sticky="ew", padx=22, pady=(20, 10))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="Audit report",
            font=self.fonts.h2,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            header,
            text=(
                f"{self.report.target_ssid or 'Unknown target'}"
                + (f" · {self.report.target_bssid}" if self.report.target_bssid else "")
            ),
            font=self.fonts.small,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        actions = ctk.CTkFrame(header, fg_color=theme.TRANSPARENT)
        actions.grid(row=0, column=1, rowspan=2, sticky="e")
        Badge(
            actions,
            text=self.report.status.value.replace("_", " ").title(),
            kind=_STATUS_KIND.get(self.report.status, "neutral"),
            dot=True,
            fonts=self.fonts,
        ).grid(row=0, column=0, padx=(0, 10))
        ctk.CTkButton(
            actions,
            text="Close",
            command=self.close,
            width=82,
            height=32,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        ).grid(row=0, column=1)

        metrics = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        metrics.grid(row=1, column=0, sticky="ew", padx=22, pady=(0, 10))
        for column in range(4):
            metrics.grid_columnconfigure(column, weight=1, uniform="metric")
        for column, (caption, value, color) in enumerate(
            (
                ("Analyzed", f"{self.report.candidates_analyzed:,}", theme.ACCENT),
                ("Valid", f"{self.report.valid_candidates:,}", theme.CYAN),
                ("Weak", f"{self.report.weak_candidates:,}", theme.WARN),
                ("Invalid", f"{self.report.invalid_candidates:,}", theme.MUTED),
            )
        ):
            self._metric(metrics, caption, value, color, column=column)

        scroll = ctk.CTkScrollableFrame(
            self,
            fg_color=theme.TRANSPARENT,
            corner_radius=0,
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.HOVER,
        )
        scroll.grid(row=2, column=0, sticky="nsew", padx=10, pady=0)
        scroll.grid_columnconfigure(0, weight=1)

        summary = Card(
            scroll,
            title="Summary",
            subtitle=(
                f"{self.report.audit_type.value.title()} audit · "
                f"{self.report.duration_label} · "
                f"{'authorized' if self.report.authorized else 'not authorized'}"
            ),
            padding=16,
            fonts=self.fonts,
        )
        summary.grid(row=0, column=0, sticky="ew", padx=12, pady=(0, 10))
        summary.body.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            summary.body,
            text=self.report.message or "The audit completed without a message.",
            font=self.fonts.small,
            text_color=theme.TEXT,
            anchor="w",
            justify="left",
            wraplength=610,
        ).grid(row=0, column=0, sticky="w")

        details = ctk.CTkFrame(
            summary.body, fg_color=theme.RAISED, corner_radius=8
        )
        details.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        details.grid_columnconfigure(1, weight=1)
        rows = (
            ("Started", self._when(self.report.started_at)),
            ("Finished", self._when(self.report.ended_at)),
            ("Target BSSID", self.report.target_bssid or "Not specified"),
            ("Audit mode", self.report.audit_type.value.title()),
        )
        for row, (label, value) in enumerate(rows):
            ctk.CTkLabel(
                details,
                text=label,
                font=self.fonts.tiny,
                text_color=theme.FAINT,
                anchor="w",
            ).grid(row=row, column=0, sticky="w", padx=10, pady=(6 if row == 0 else 2, 2))
            ctk.CTkLabel(
                details,
                text=value,
                font=self.fonts.mono_small,
                text_color=theme.MUTED,
                anchor="w",
            ).grid(
                row=row,
                column=1,
                sticky="w",
                padx=10,
                pady=(6 if row == 0 else 2, 6 if row == len(rows) - 1 else 2),
            )

        if self._secret is not None:
            self._build_credential(scroll, row=1)

        if self.report.recommendations:
            recs = Card(
                scroll,
                title="Recommendations",
                subtitle="Local policy guidance based on the candidate set.",
                padding=16,
                fonts=self.fonts,
            )
            recs.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
            recs.body.grid_columnconfigure(0, weight=1)
            for index, tip in enumerate(self.report.recommendations):
                ctk.CTkLabel(
                    recs.body,
                    text=f"•  {tip}",
                    font=self.fonts.small,
                    text_color=theme.MUTED,
                    anchor="w",
                    justify="left",
                    wraplength=610,
                ).grid(row=index, column=0, sticky="w", pady=2)

        if self.report.warnings:
            warnings = Card(
                scroll,
                title="Cleanup warnings",
                subtitle="Review these before trusting the live result.",
                padding=16,
                fonts=self.fonts,
            )
            warnings.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 10))
            warnings.body.grid_columnconfigure(0, weight=1)
            for index, warning in enumerate(self.report.warnings):
                ctk.CTkLabel(
                    warnings.body,
                    text=f"•  {warning}",
                    font=self.fonts.small,
                    text_color=theme.WARN,
                    anchor="w",
                    justify="left",
                    wraplength=610,
                ).grid(row=index, column=0, sticky="w", pady=2)

        footer = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        footer.grid(row=3, column=0, sticky="ew", padx=22, pady=(8, 18))
        footer.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            footer,
            text=(
                "Reports contain counts and metadata only. The candidate is never "
                "written to disk or activity logs."
            ),
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=500,
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(
            footer,
            text="Copy summary",
            command=self.copy_summary,
            width=122,
            height=32,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        ).grid(row=0, column=1, padx=(8, 0), sticky="e")

    def _metric(self, parent, caption: str, value: str, color: str, *, column: int) -> None:
        tile = ctk.CTkFrame(
            parent,
            fg_color=theme.SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER,
        )
        tile.grid(
            row=0,
            column=column,
            sticky="nsew",
            padx=(0 if column == 0 else 5, 0 if column == 3 else 5),
        )
        tile.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            tile,
            text=caption.upper(),
            font=self.fonts.tiny_bold,
            text_color=theme.FAINT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(9, 0))
        ctk.CTkLabel(
            tile,
            text=value,
            font=self.fonts.stat_small,
            text_color=color,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=12, pady=(2, 9))

    def _build_credential(self, parent, *, row: int) -> None:
        card = Card(
            parent,
            title="Verified passphrase",
            subtitle="Masked by default. Reveal or copy it only when needed.",
            padding=16,
            fonts=self.fonts,
            border_color=theme.SUCCESS,
        )
        card.grid(row=row, column=0, sticky="ew", padx=12, pady=(0, 10))
        card.body.grid_columnconfigure(0, weight=1)

        self.secret_label = ctk.CTkLabel(
            card.body,
            text=_MASK,
            font=self.fonts.mono,
            text_color=theme.MUTED,
            anchor="w",
        )
        self.secret_label.grid(row=0, column=0, sticky="w")

        buttons = ctk.CTkFrame(card.body, fg_color=theme.TRANSPARENT)
        buttons.grid(row=0, column=1, sticky="e")
        self.reveal_button = ctk.CTkButton(
            buttons,
            text="Reveal",
            command=self.toggle_reveal,
            width=84,
            height=30,
            corner_radius=8,
            fg_color=theme.RAISED,
            hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=self.fonts.small_bold,
        )
        self.reveal_button.grid(row=0, column=0, padx=(0, 6))
        self.copy_button = ctk.CTkButton(
            buttons,
            text="Copy",
            command=self.copy_credential,
            width=74,
            height=30,
            corner_radius=8,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color=theme.WHITE,
            font=self.fonts.small_bold,
        )
        self.copy_button.grid(row=0, column=1)

        ctk.CTkLabel(
            card.body,
            text=(
                "Copying uses the clipboard guard, so the value is cleared "
                f"after {self.app.clipboard.clear_after_seconds}s."
                if self.app.clipboard.clear_after_seconds
                else "Clipboard auto-clear is disabled in Settings."
            ),
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
            justify="left",
            wraplength=560,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

    # ------------------------------------------------------------------ actions
    def toggle_reveal(self) -> None:
        if self._secret is None:
            return
        self._revealed = not self._revealed
        self.secret_label.configure(
            text=self._secret.reveal() if self._revealed else _MASK,
            text_color=theme.CYAN if self._revealed else theme.MUTED,
        )
        self.reveal_button.configure(text="Hide" if self._revealed else "Reveal")

    def copy_credential(self) -> None:
        if self._secret is None:
            return
        value = self._secret.reveal()
        self.app.clipboard.copy(value)
        self.app.logger.protect_secret(value)
        seconds = self.app.clipboard.clear_after_seconds
        suffix = f" It will be cleared in {seconds}s." if seconds else ""
        self.app.toast_message(f"Verified passphrase copied.{suffix}")
        self.app.logger.log(
            "AUDIT", "Verified passphrase copied from the report.", status="success"
        )

    def copy_summary(self) -> None:
        lines = [
            f"WiFi Explorer audit report — {self.report.target_ssid or 'unknown target'}",
            f"Status: {self.report.status.value.replace('_', ' ').title()}",
            f"Mode: {self.report.audit_type.value.title()}",
            f"Authorized: {'yes' if self.report.authorized else 'no'}",
            f"Started: {self._when(self.report.started_at)}",
            f"Finished: {self._when(self.report.ended_at)}",
            f"Duration: {self.report.duration_label}",
            f"Analyzed: {self.report.candidates_analyzed:,}",
            f"Valid: {self.report.valid_candidates:,}",
            f"Weak: {self.report.weak_candidates:,}",
            f"Invalid: {self.report.invalid_candidates:,}",
            "",
            self.report.message or "No message.",
        ]
        if self.report.recommendations:
            lines.extend(("", "Recommendations:"))
            lines.extend(f"- {tip}" for tip in self.report.recommendations)
        if self.report.warnings:
            lines.extend(("", "Cleanup warnings:"))
            lines.extend(f"- {warning}" for warning in self.report.warnings)
        if self._secret is not None:
            lines.extend(("", "Credential: verified (hidden in this summary)."))
        try:
            self.clipboard_clear()
            self.clipboard_append("\n".join(lines))
            self.update_idletasks()
        except Exception as exc:
            self.app.toast_message(f"Could not copy the summary: {exc}", kind="error")
            return
        self.app.toast_message("Audit summary copied without the credential.")
        self.app.logger.log("AUDIT", "Audit summary copied.", status="info")

    # ------------------------------------------------------------------ window
    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.secret_label.configure(text=_MASK, text_color=theme.MUTED)
            self._revealed = False
        except Exception:
            pass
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
            width, height = 720, 680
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

    @staticmethod
    def _when(value) -> str:
        if value is None:
            return "—"
        try:
            return value.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return str(value)
