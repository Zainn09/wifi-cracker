"""Dashboard: live connection, scan/profile stats and quick actions."""

from __future__ import annotations

from dataclasses import dataclass

import customtkinter as ctk

from core.models import SecurityType
from ui import theme
from ui.views.base import BaseView
from ui.widgets import Badge, Card, StatCard
from utils.logger import LogEntry
from utils.threading_utils import KIND_ERROR, KIND_RESULT, TaskEvent

_STATUS_COLOR = {
    "success": theme.SUCCESS,
    "warning": theme.WARN,
    "error": theme.DANGER,
    "info": theme.CYAN,
}


@dataclass
class _QuickAction:
    title: str
    subtitle: str
    icon: str
    page: str


_ACTIONS = (
    _QuickAction(
        "Scan networks",
        "Find nearby access points and compare signal.",
        theme.NAV_ICONS["networks"],
        "networks",
    ),
    _QuickAction(
        "Recover passwords",
        "Reveal keys saved on this Windows account.",
        theme.NAV_ICONS["passwords"],
        "passwords",
    ),
    _QuickAction(
        "Generate candidates",
        "Build and export offline password lists.",
        theme.NAV_ICONS["generator"],
        "generator",
    ),
    _QuickAction(
        "Authorized audit",
        "Score candidates and run one gated check.",
        theme.NAV_ICONS["audit"],
        "audit",
    ),
)


class DashboardView(BaseView):
    key = "dashboard"
    title = "Dashboard"
    subtitle = "Your Wi-Fi, saved profiles and recent activity at a glance."
    icon = theme.NAV_ICONS["dashboard"]

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._activity_after: str | None = None
        self._activity_signature = None
        self._connected_ssid = ""
        self._build()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.stats = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        self.stats.grid(row=0, column=0, sticky="ew")
        for column in range(4):
            self.stats.grid_columnconfigure(column, weight=1, uniform="stat")

        self.connection_card = StatCard(
            self.stats,
            caption="Connection",
            value="Checking…",
            detail="Reading the adapter state.",
            icon=theme.NAV_ICONS["networks"],
            fonts=self.fonts,
        )
        self.connection_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.networks_card = StatCard(
            self.stats,
            caption="Nearby networks",
            value="—",
            detail="Run a scan to see nearby access points.",
            icon=theme.NAV_ICONS["networks"],
            accent=theme.CYAN,
            fonts=self.fonts,
        )
        self.networks_card.grid(row=0, column=1, sticky="nsew", padx=6)
        self.profiles_card = StatCard(
            self.stats,
            caption="Saved profiles",
            value="—",
            detail="Profiles stored for this Windows account.",
            icon=theme.NAV_ICONS["passwords"],
            accent=theme.SUCCESS,
            fonts=self.fonts,
        )
        self.profiles_card.grid(row=0, column=2, sticky="nsew", padx=6)
        self.open_card = StatCard(
            self.stats,
            caption="Open networks",
            value="—",
            detail="No scan yet; open networks are worth avoiding.",
            icon=theme.NAV_ICONS["audit"],
            accent=theme.WARN,
            fonts=self.fonts,
        )
        self.open_card.grid(row=0, column=3, sticky="nsew", padx=(6, 0))

        lower = ctk.CTkFrame(self, fg_color=theme.TRANSPARENT)
        lower.grid(row=1, column=0, sticky="nsew", pady=(16, 0))
        lower.grid_columnconfigure(0, weight=5)
        lower.grid_columnconfigure(1, weight=4)
        lower.grid_rowconfigure(0, weight=1)

        self.actions_card = Card(
            lower,
            title="Quick actions",
            subtitle="Everything runs locally on this machine.",
            fonts=self.fonts,
        )
        self.actions_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.actions_card.body.grid_columnconfigure(0, weight=1, uniform="action")
        self.actions_card.body.grid_columnconfigure(1, weight=1, uniform="action")
        self.actions_card.body.grid_rowconfigure(0, weight=1)
        self.actions_card.body.grid_rowconfigure(1, weight=1)
        for index, action in enumerate(_ACTIONS):
            self._build_action(action, index // 2, index % 2)

        self.activity_card = Card(
            lower,
            title="Recent activity",
            fonts=self.fonts,
        )
        self.activity_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.activity_card.add_action("View logs", lambda: self.app.show_page("logs"))
        self.activity_card.body.grid_columnconfigure(0, weight=1)
        self.activity_rows = ctk.CTkFrame(
            self.activity_card.body, fg_color=theme.TRANSPARENT
        )
        self.activity_rows.grid(row=0, column=0, sticky="nsew")
        self.activity_rows.grid_columnconfigure(0, weight=1)
        self.activity_card.body.grid_rowconfigure(0, weight=1)
        self.empty_activity = ctk.CTkLabel(
            self.activity_card.body,
            text="Activity appears here as you scan, recover and audit.",
            font=self.fonts.small,
            text_color=theme.FAINT,
            wraplength=360,
            justify="left",
        )
        self._render_activity()

    def _build_action(self, action: _QuickAction, row: int, column: int) -> None:
        card = Card(
            self.actions_card.body,
            padding=14,
            interactive=True,
            fonts=self.fonts,
        )
        card.grid(
            row=row,
            column=column,
            sticky="nsew",
            padx=(0, 6) if column == 0 else (6, 0),
            pady=(0, 6) if row == 0 else (6, 0),
        )
        card.grid_columnconfigure(1, weight=1)
        icon = ctk.CTkLabel(
            card.body,
            text=action.icon,
            font=(self.fonts.icon_family, 20),
            text_color=theme.ACCENT,
            width=28,
        )
        icon.grid(row=0, column=0, rowspan=2, padx=(0, 10), sticky="n")
        ctk.CTkLabel(
            card.body,
            text=action.title,
            font=self.fonts.body_bold,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(
            card.body,
            text=action.subtitle,
            font=self.fonts.tiny,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=190,
        ).grid(row=1, column=1, sticky="w", pady=(2, 0))

        def open_page(_widget=None, page=action.page) -> None:
            self.app.show_page(page)
            if page == "networks":
                view = self.app.get_view("networks")
                rescan = getattr(view, "rescan", None)
                if callable(rescan):
                    rescan()

        card.bind_click(open_page)

    # ------------------------------------------------------------------ data
    def on_show(self) -> None:
        self.app.set_page_subtitle(self.subtitle)
        self.refresh()
        self._schedule_activity_refresh()

    def on_hide(self) -> None:
        if self._activity_after is not None:
            try:
                self.after_cancel(self._activity_after)
            except Exception:
                pass
            self._activity_after = None

    def refresh(self) -> None:
        self.app.start_task("dashboard:status", self._status_worker)

    def _status_worker(self, _context) -> dict:
        snapshot: dict = {
            "health": self.app.services.manager.health(),
            "profiles": None,
            "profiles_connected": 0,
            "scan": self.app.services.scan.last_result,
        }
        try:
            profiles = self.app.services.profiles.list_profiles()
            snapshot["profiles"] = len(profiles)
            snapshot["profiles_connected"] = sum(1 for row in profiles if row.is_connected)
        except Exception:
            snapshot["profiles"] = None
        return snapshot

    def handle_task_event(self, event: TaskEvent) -> None:
        if event.key != "dashboard:status":
            return
        if event.kind == KIND_RESULT:
            self._apply_snapshot(event.payload or {})
        elif event.kind == KIND_ERROR:
            self.actions_card.subtitle_label.configure(
                text=f"Status check failed: {event.error}", text_color=theme.WARN
            )

    def _apply_snapshot(self, snapshot: dict) -> None:
        health = snapshot.get("health") or {}
        scan = snapshot.get("scan")
        connected = health.get("connected")
        adapter = health.get("adapter")
        error = health.get("error")

        profile_count = snapshot.get("profiles")
        if profile_count is not None:
            self.profiles_card.set_value(
                f"{profile_count:,}",
                f"{snapshot.get('profiles_connected', 0)} connected · keys stay masked",
            )
            self.app.set_profile_count(profile_count)
        else:
            self.profiles_card.set_value("—", "Profile list unavailable.")

        networks = list(getattr(scan, "networks", []) or [])
        if scan is not None:
            band_counts: dict[str, int] = {}
            for network in networks:
                band_counts[network.band.value] = band_counts.get(network.band.value, 0) + 1
            detail = " · ".join(
                f"{count} on {band}" for band, count in sorted(band_counts.items())
            ) or "No access points in the last scan."
            self.networks_card.set_value(f"{len(networks):,}", detail)
            self.app.set_last_scan(scan.scanned_at or "No scan yet")
            open_networks = [n for n in networks if n.security is SecurityType.OPEN]
            if open_networks:
                names = ", ".join(network.display_ssid for network in open_networks[:2])
                suffix = "…" if len(open_networks) > 2 else ""
                self.open_card.set_value(
                    f"{len(open_networks):,}", f"Avoid open networks: {names}{suffix}"
                )
                self.open_card.set_accent(theme.DANGER)
            else:
                self.open_card.set_value(
                    "0", "No open networks in the last scan." if networks else "No scan yet."
                )
                self.open_card.set_accent(theme.SUCCESS)
        else:
            self.networks_card.set_value("—", "Run a scan to see nearby access points.")
            self.open_card.set_value("—", "No scan yet.")
            self.app.set_last_scan("No scan yet")

        if error:
            self.connection_card.set_value("Unavailable", str(error)[:120])
            self.connection_card.set_accent(theme.DANGER)
            self._connected_ssid = ""
            return

        if connected:
            self._connected_ssid = str(connected)
            match = next((n for n in networks if n.ssid == connected), None)
            detail = "Connected"
            if match is not None:
                detail = (
                    f"{match.signal_percent}% signal · {match.security_label} · "
                    f"{match.band.value}"
                )
            self.connection_card.set_value(str(connected), detail)
            self.connection_card.set_accent(theme.SUCCESS)
        else:
            self._connected_ssid = ""
            self.connection_card.set_value(
                "Not connected",
                f"{adapter} is ready." if adapter else "No wireless adapter found.",
            )
            self.connection_card.set_accent(theme.MUTED)

    # ------------------------------------------------------------------ activity
    def _schedule_activity_refresh(self) -> None:
        if self._activity_after is not None:
            return
        self._activity_after = self.after(1800, self._activity_tick)

    def _activity_tick(self) -> None:
        self._activity_after = None
        self._render_activity()
        if self.winfo_ismapped():
            self._schedule_activity_refresh()

    def _render_activity(self) -> None:
        entries = list(reversed(self.app.logger.entries()))[:6]
        signature = tuple((entry.timestamp, entry.message, entry.level) for entry in entries)
        if signature == self._activity_signature:
            return
        self._activity_signature = signature
        for child in self.activity_rows.winfo_children():
            child.destroy()
        if not entries:
            self.empty_activity.grid(row=1, column=0, sticky="w", pady=(4, 0))
            return
        self.empty_activity.grid_remove()
        for row, entry in enumerate(entries):
            self._activity_row(row, entry)

    def _activity_row(self, row: int, entry: LogEntry) -> None:
        line = ctk.CTkFrame(self.activity_rows, fg_color=theme.TRANSPARENT)
        line.grid(row=row, column=0, sticky="ew", pady=2)
        line.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(
            line,
            text="●",
            font=(self.fonts.family, 9),
            text_color=_STATUS_COLOR.get(entry.status, theme.MUTED),
            width=14,
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            line,
            text=entry.timestamp.strftime("%H:%M:%S"),
            font=self.fonts.mono_small,
            text_color=theme.FAINT,
            width=58,
            anchor="w",
        ).grid(row=0, column=1, sticky="w", padx=(0, 6))
        ctk.CTkLabel(
            line,
            text=entry.message,
            font=self.fonts.small,
            text_color=theme.MUTED,
            anchor="w",
        ).grid(row=0, column=2, sticky="ew")
        badge = Badge(line, text=entry.category, kind=_badge_kind(entry), fonts=self.fonts)
        badge.grid(row=0, column=3, padx=(6, 0))


def _badge_kind(entry: LogEntry) -> str:
    if entry.level == "ERROR":
        return "error"
    if entry.level == "WARNING":
        return "warning"
    if entry.status == "success":
        return "success"
    return "neutral"
