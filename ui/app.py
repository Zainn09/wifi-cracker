"""Application shell: window chrome, sidebar router, top bar, status bar, pump.

The shell owns the long-lived services and the single :class:`TaskRunner`. Views
are created lazily, receive every queue event and never block the Tk thread.
"""

from __future__ import annotations

import importlib
import re
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import customtkinter as ctk

from config import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_WINDOW_HEIGHT,
    DEFAULT_WINDOW_WIDTH,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
)
from core.app_state import AppState, StateSnapshot
from core.authorization import AuthorizationManager
from core.combination_generator import GeneratorSettings
from core.dictionary_manager import DictionaryManager
from core.live_verifier import LiveVerifier
from core.network_manager import NetworkManager
from core.offline_auditor import OfflineAuditor
from core.password_recovery import PasswordRecoveryService
from core.saved_profiles import SavedProfileService
from core.wifi_scanner import ScanService
from ui import theme
from ui.theme import build_fonts
from ui.views.base import BaseView
from ui.views.placeholder import PlaceholderView
from ui.widgets import Badge, NavButton, Toast
from utils.config_store import ConfigStore
from utils.logger import ActivityLogger
from utils.security import ClipboardGuard
from utils.threading_utils import (
    KIND_ERROR,
    KIND_RESULT,
    TaskEvent,
    TaskRunner,
)
from utils.windows_permissions import platform_info


@dataclass(frozen=True)
class PageSpec:
    key: str
    title: str
    subtitle: str
    icon: str
    module: str
    class_name: str


PAGES: tuple[PageSpec, ...] = (
    PageSpec(
        "dashboard",
        "Dashboard",
        "Your Wi-Fi, saved profiles and recent activity at a glance.",
        theme.NAV_ICONS["dashboard"],
        "ui.views.dashboard",
        "DashboardView",
    ),
    PageSpec(
        "networks",
        "Available Networks",
        "Scan nearby access points and inspect signal, band and security.",
        theme.NAV_ICONS["networks"],
        "ui.views.networks",
        "NetworksView",
    ),
    PageSpec(
        "passwords",
        "Saved Wi-Fi Passwords",
        "Recover keys for Wi-Fi profiles saved on this Windows account.",
        theme.NAV_ICONS["passwords"],
        "ui.views.passwords",
        "PasswordsView",
    ),
    PageSpec(
        "generator",
        "Password Generator",
        "Build candidate lists and clean dictionaries entirely offline.",
        theme.NAV_ICONS["generator"],
        "ui.views.generator",
        "GeneratorView",
    ),
    PageSpec(
        "audit",
        "Authorized Security Audit",
        "Offline policy analysis plus one gated, permission-based check.",
        theme.NAV_ICONS["audit"],
        "ui.views.audit",
        "AuditView",
    ),
    PageSpec(
        "logs",
        "Activity Logs",
        "Secret-redacted local activity history with filters and export.",
        theme.NAV_ICONS["logs"],
        "ui.views.logs",
        "LogsView",
    ),
    PageSpec(
        "settings",
        "Settings",
        "Preferences persisted to data/config.json on this machine.",
        theme.NAV_ICONS["settings"],
        "ui.views.settings",
        "SettingsView",
    ),
    PageSpec(
        "about",
        "About",
        "Purpose, safety model, privacy guarantees and license.",
        theme.NAV_ICONS["about"],
        "ui.views.about",
        "AboutView",
    ),
)

PAGES_BY_KEY = {page.key: page for page in PAGES}
_HEALTH_INTERVAL_MS = 8_000
_GEOMETRY_RE = re.compile(r"^(\d+)x(\d+)([+-]\d+)([+-]\d+)$")


@dataclass
class AppServices:
    manager: NetworkManager
    scan: ScanService
    profiles: SavedProfileService
    recovery: PasswordRecoveryService
    authorization: AuthorizationManager
    auditor: OfflineAuditor
    verifier: LiveVerifier
    dictionary: DictionaryManager
    generator: GeneratorSettings


def build_services(manager: NetworkManager) -> AppServices:
    return AppServices(
        manager=manager,
        scan=ScanService(manager),
        profiles=SavedProfileService(manager),
        recovery=PasswordRecoveryService(manager),
        authorization=AuthorizationManager(),
        auditor=OfflineAuditor(),
        verifier=LiveVerifier(manager, AuthorizationManager()),
        dictionary=DictionaryManager(),
        generator=GeneratorSettings(),
    )


class App(ctk.CTk):
    """Main window. Instantiate once from :mod:`main`."""

    def __init__(
        self,
        *,
        config_store: ConfigStore | None = None,
        manager: NetworkManager | None = None,
        services: AppServices | None = None,
        geometry: str | None = None,
        start_page: str | None = None,
        enable_health: bool = True,
    ) -> None:
        self._config_store = config_store or ConfigStore()
        self.settings = self._config_store.load()
        theme.apply_appearance(self.settings.appearance)

        super().__init__()
        self.title(f"{APP_NAME} {APP_VERSION}")
        self.minsize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
        theme.configure_window(self)
        self.fonts = build_fonts(self)
        theme.apply_ttk_style(self, self.fonts)

        self._closing = False
        self._after_ids: set[str] = set()
        self._views: dict[str, BaseView] = {}
        self._nav_buttons: dict[str, NavButton] = {}
        self._current_key = ""
        self._connected = False
        self._pulse_on = True
        self._worker_text = ""
        self._health_enabled = bool(enable_health)
        self._health_error_logged = False
        self.platform = platform_info()

        self.tasks = TaskRunner()
        self.manager = manager or NetworkManager()
        self.services = services or build_services(self.manager)
        if services is not None:
            self.manager = services.manager
        # The verifier must share the same authorization object as the audit view.
        self.services.verifier = LiveVerifier(self.services.manager, self.services.authorization)
        self.app_state = AppState()
        if self.services.scan.last_result is not None:
            self.app_state.set_scan(self.services.scan.last_result, notify=False)
        self.clipboard = ClipboardGuard(self, self.settings.clipboard_clear_seconds)
        self.logger = ActivityLogger(min_level=self.settings.log_level)
        self.logger.log(
            "SYSTEM",
            f"{APP_NAME} {APP_VERSION} started",
            detail=f"{self.platform.summary} · user {self.platform.user}",
            status="success",
        )

        self._build_layout()
        self._apply_geometry(geometry)
        self._bind_shortcuts()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.app_state.add_listener(self._on_state_changed)
        self._on_state_changed(self.app_state.snapshot())

        initial = start_page or self.settings.last_page or "dashboard"
        self.show_page(initial)
        self._schedule_pump()
        self._schedule_pulse()
        if self._health_enabled:
            self._schedule_health(300)

    # ------------------------------------------------------------------ layout
    def _build_layout(self) -> None:
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=0, minsize=theme.SIDEBAR_WIDTH)
        self.grid_columnconfigure(1, weight=1)

        self.sidebar = ctk.CTkFrame(
            self, width=theme.SIDEBAR_WIDTH, corner_radius=0, fg_color=theme.SURFACE
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_columnconfigure(0, weight=1)
        self.sidebar.grid_rowconfigure(2, weight=1)
        self._build_brand()
        self._build_navigation()
        self._build_sidebar_footer()

        self.main = ctk.CTkFrame(self, corner_radius=0, fg_color=theme.BG)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_columnconfigure(0, weight=1)
        self.main.grid_rowconfigure(1, weight=1)
        self._build_topbar()

        self.content = ctk.CTkFrame(self.main, corner_radius=0, fg_color=theme.BG)
        self.content.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=theme.CONTENT_PADDING_X,
            pady=(0, theme.CONTENT_PADDING_Y),
        )
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        self._build_statusbar()
        self.toast = Toast(self, fonts=self.fonts)

    def _build_brand(self) -> None:
        brand = ctk.CTkFrame(self.sidebar, fg_color=theme.TRANSPARENT)
        brand.grid(row=0, column=0, sticky="ew", padx=18, pady=(20, 16))
        brand.grid_columnconfigure(1, weight=1)

        logo = ctk.CTkFrame(
            brand, width=38, height=38, corner_radius=11, fg_color=theme.ACCENT
        )
        logo.grid(row=0, column=0, rowspan=2, padx=(0, 12))
        logo.grid_propagate(False)
        ctk.CTkLabel(
            logo,
            text=theme.NAV_ICONS["networks"],
            font=self.fonts.icon,
            text_color=theme.WHITE,
        ).place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkLabel(
            brand,
            text=APP_NAME,
            font=self.fonts.h3,
            text_color=theme.TEXT,
            anchor="w",
        ).grid(row=0, column=1, sticky="sw")
        ctk.CTkLabel(
            brand,
            text=f"v{APP_VERSION} · local-first",
            font=self.fonts.tiny,
            text_color=theme.MUTED,
            anchor="w",
        ).grid(row=1, column=1, sticky="nw")

    def _build_navigation(self) -> None:
        nav = ctk.CTkFrame(self.sidebar, fg_color=theme.TRANSPARENT)
        nav.grid(row=1, column=0, sticky="new", padx=12)
        nav.grid_columnconfigure(0, weight=1)
        for row, (key, label) in enumerate(theme.NAV_ITEMS):
            button = NavButton(
                nav,
                icon=theme.NAV_ICONS[key],
                text=label,
                command=lambda page=key: self.show_page(page),
                fonts=self.fonts,
            )
            button.grid(row=row, column=0, sticky="ew", pady=2)
            self._nav_buttons[key] = button

    def _build_sidebar_footer(self) -> None:
        footer = ctk.CTkFrame(self.sidebar, fg_color=theme.TRANSPARENT)
        footer.grid(row=3, column=0, sticky="ew", padx=18, pady=(10, 18))
        footer.grid_columnconfigure(0, weight=1)

        ctk.CTkFrame(footer, height=1, fg_color=theme.BORDER).grid(
            row=0, column=0, sticky="ew", pady=(0, 14)
        )
        badge = Badge(
            footer,
            text="LOCAL ONLY",
            kind="success",
            dot=True,
            fonts=self.fonts,
        )
        badge.grid(row=1, column=0, sticky="w")
        ctk.CTkLabel(
            footer,
            text="No telemetry. Nothing is uploaded.",
            font=self.fonts.tiny,
            text_color=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=190,
        ).grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.backend_label = ctk.CTkLabel(
            footer,
            text="backend: checking…",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
            anchor="w",
        )
        self.backend_label.grid(row=3, column=0, sticky="w", pady=(10, 0))

    def _build_topbar(self) -> None:
        topbar = ctk.CTkFrame(self.main, fg_color=theme.BG, corner_radius=0)
        topbar.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=theme.CONTENT_PADDING_X,
            pady=(16, 10),
        )
        topbar.grid_columnconfigure(0, weight=1)

        titles = ctk.CTkFrame(topbar, fg_color=theme.TRANSPARENT)
        titles.grid(row=0, column=0, sticky="w")
        self.title_label = ctk.CTkLabel(
            titles, text="", font=self.fonts.h1, text_color=theme.TEXT, anchor="w"
        )
        self.title_label.grid(row=0, column=0, sticky="w")
        self.subtitle_label = ctk.CTkLabel(
            titles,
            text="",
            font=self.fonts.body,
            text_color=theme.MUTED,
            anchor="w",
        )
        self.subtitle_label.grid(row=1, column=0, sticky="w", pady=(2, 0))

        status = ctk.CTkFrame(topbar, fg_color=theme.TRANSPARENT)
        status.grid(row=0, column=1, sticky="e")
        self.adapter_badge = Badge(
            status, text="Checking Wi-Fi…", kind="neutral", dot=True, fonts=self.fonts
        )
        self.adapter_badge.grid(row=0, column=0, padx=(0, 10))
        self.adapter_badge.bind_click(lambda: self.show_page("networks"))
        self.pulse_label = ctk.CTkLabel(
            status, text="●", font=self.fonts.body_bold, text_color=theme.MUTED
        )
        self.pulse_label.grid(row=0, column=1)

    def _build_statusbar(self) -> None:
        bar = ctk.CTkFrame(
            self, corner_radius=0, fg_color=theme.SURFACE, height=theme.STATUSBAR_HEIGHT
        )
        bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(7, weight=1)

        self.adapter_status = ctk.CTkLabel(
            bar, text="Wi-Fi: checking…", font=self.fonts.tiny, text_color=theme.MUTED
        )
        self.adapter_status.grid(row=0, column=0, padx=(14, 8), pady=6, sticky="w")
        self._separator(bar, 1)
        self.last_scan_label = ctk.CTkLabel(
            bar, text="No scan yet", font=self.fonts.tiny, text_color=theme.MUTED
        )
        self.last_scan_label.grid(row=0, column=2, padx=8, pady=6, sticky="w")
        self._separator(bar, 3)
        self.profile_count_label = ctk.CTkLabel(
            bar, text="Profiles: —", font=self.fonts.tiny, text_color=theme.MUTED
        )
        self.profile_count_label.grid(row=0, column=4, padx=8, pady=6, sticky="w")
        self._separator(bar, 5)
        self.worker_label = ctk.CTkLabel(
            bar, text="Idle", font=self.fonts.tiny, text_color=theme.MUTED
        )
        self.worker_label.grid(row=0, column=6, padx=8, pady=6, sticky="w")
        self.version_label = ctk.CTkLabel(
            bar,
            text=f"v{APP_VERSION}",
            font=self.fonts.tiny,
            text_color=theme.FAINT,
        )
        self.version_label.grid(row=0, column=8, padx=(8, 14), pady=6, sticky="e")

    def _separator(self, parent, column: int) -> None:
        ctk.CTkLabel(
            parent, text="·", font=self.fonts.tiny, text_color=theme.FAINT
        ).grid(row=0, column=column, pady=6)

    def _on_state_changed(self, snapshot: StateSnapshot) -> None:
        self.set_last_scan(snapshot.last_scan or "No scan yet")
        if snapshot.profiles_loaded:
            self.set_profile_count(snapshot.profile_count)

    # ------------------------------------------------------------------ routing
    def show_page(self, key: str) -> None:
        spec = PAGES_BY_KEY.get(key) or PAGES_BY_KEY["dashboard"]
        if spec.key == self._current_key:
            view = self._views.get(spec.key)
            if view is not None:
                view.on_show()
                self._update_page_labels(spec)
            return

        previous = self._views.get(self._current_key)
        if previous is not None:
            try:
                previous.on_hide()
            except Exception:
                self._log_ui_error("hide", previous.key)
            previous.grid_remove()

        view = self._views.get(spec.key)
        if view is None:
            view = self._create_view(spec)
            self._views[spec.key] = view
        view.grid(row=0, column=0, sticky="nsew")
        self._current_key = spec.key
        self._update_page_labels(spec)
        for nav_key, button in self._nav_buttons.items():
            button.set_active(nav_key == spec.key)
        try:
            view.on_show()
        except Exception:
            self._log_ui_error("show", spec.key)
        self.settings.last_page = spec.key

    def _create_view(self, spec: PageSpec) -> BaseView:
        try:
            module = importlib.import_module(spec.module)
            view_class = getattr(module, spec.class_name)
            return view_class(self.content, self)
        except (ImportError, AttributeError):
            self.logger.debug(
                "UI", f"{spec.module} is not available yet; using placeholder."
            )
        except Exception as exc:
            self.logger.error(
                "UI",
                f"Could not open the {spec.title} page.",
                detail=f"{type(exc).__name__}: {exc}",
            )
            self.toast.show(
                f"{spec.title} failed to load. The placeholder is shown instead.",
                kind="error",
            )
        return PlaceholderView(self.content, self, spec=spec)

    def _update_page_labels(self, spec: PageSpec) -> None:
        self.title_label.configure(text=spec.title)
        self.set_page_subtitle(spec.subtitle)

    def set_page_subtitle(self, text: str) -> None:
        self.subtitle_label.configure(text=text)

    def current_view(self) -> BaseView | None:
        return self._views.get(self._current_key)

    def get_view(self, key: str) -> BaseView | None:
        return self._views.get(key)

    # ------------------------------------------------------------------ cross-view flows
    def open_audit_for(self, network) -> None:
        """Navigate to Authorized Security Audit and pre-select a scanned network."""
        self.show_page("audit")
        view = self.get_view("audit")
        handler = getattr(view, "select_network", None)
        if callable(handler):
            handler(network)

    def open_audit_with_dictionary(self, path: Path) -> None:
        """Navigate to Authorized Security Audit with a dictionary file pre-selected."""
        self.show_page("audit")
        view = self.get_view("audit")
        handler = getattr(view, "use_dictionary", None)
        if callable(handler):
            handler(path)

    def open_audit_with_generator(self) -> None:
        """Navigate to Authorized Security Audit using the current generator settings."""
        self.show_page("audit")
        view = self.get_view("audit")
        handler = getattr(view, "use_generator", None)
        if callable(handler):
            handler()

    def open_generator_tab(self, tab: str = "Generator") -> None:
        """Navigate to Password Generator and focus either Generator or Dictionary."""
        self.show_page("generator")
        view = self.get_view("generator")
        handler = getattr(view, "select_tab", None)
        if callable(handler):
            handler(tab)

    # ------------------------------------------------------------------ services
    def start_task(self, key: str, worker: Callable) -> bool:
        started = self.tasks.submit(key, worker)
        if not started:
            self.toast.show("That operation is already running.", kind="warning")
        return started

    def cancel_task(self, key: str) -> None:
        self.tasks.cancel(key)

    def toast_message(self, message: str, kind: str = "info") -> None:
        self.toast.show(message, kind=kind)

    def set_adapter_status(self, text: str, connected: bool | None = None) -> None:
        self.adapter_status.configure(text=text)
        if connected is not None:
            self._connected = bool(connected)

    def set_last_scan(self, when: datetime | str) -> None:
        if isinstance(when, datetime):
            text = f"Last scan {when.strftime('%H:%M:%S')}"
        else:
            text = str(when)
        self.last_scan_label.configure(text=text)

    def set_profile_count(self, count: int | None) -> None:
        text = "Profiles: —" if count is None else f"Profiles: {int(count):,}"
        self.profile_count_label.configure(text=text)

    def refresh_profiles(self, *, force: bool = False) -> None:
        if self._closing or self.tasks.is_running("app:profiles"):
            return
        if not force and self.app_state.profiles_loaded:
            return
        self.tasks.submit("app:profiles", self._profiles_worker)

    def refresh_profile_count(self) -> None:
        self.refresh_profiles(force=True)

    def refresh_health(self) -> None:
        if self._closing or self.tasks.is_running("app:health"):
            return
        self.tasks.submit("app:health", self._health_worker)

    def refresh_shared_state(self, *, force_profiles: bool = False) -> None:
        """Refresh health and the profile list without starting a scan."""
        self.refresh_health()
        self.refresh_profiles(force=force_profiles)

    # ------------------------------------------------------------------ preferences
    @property
    def config_path(self):
        """Path of the JSON file that stores these preferences."""
        return self._config_store.path

    def persist_settings(self) -> None:
        """Validate and atomically write preferences without touching runtime state."""
        self.settings.validated()
        self._config_store.save(self.settings)

    def apply_runtime_settings(self) -> None:
        """Push saved preferences into services and any live views."""
        self.logger.set_min_level(self.settings.log_level)
        self.clipboard.clear_after_seconds = self.settings.clipboard_clear_seconds
        for view in list(self._views.values()):
            try:
                view.on_settings_changed()
            except Exception:
                self._log_ui_error("settings", view.key)

    def save_settings(self) -> None:
        self.persist_settings()
        self.apply_runtime_settings()

    def reset_settings(self):
        """Restore defaults on disk and in memory, then apply them."""
        self.settings = self._config_store.reset()
        self.apply_runtime_settings()
        return self.settings

    def log_activity(self, category: str, message: str, **kwargs) -> None:
        self.logger.log(category, message, **kwargs)

    # ------------------------------------------------------------------ queue pump
    def _schedule_pump(self) -> None:
        self._later(90, self._pump)

    def _pump(self) -> None:
        if self._closing:
            return
        for event in self.tasks.poll():
            if event.key.startswith("app:"):
                try:
                    self._handle_app_event(event)
                except Exception:
                    self._log_ui_error("app-event", event.key)
            for view in list(self._views.values()):
                try:
                    view.handle_task_event(event)
                except Exception:
                    self._log_ui_error("task-event", view.key)
        running = self.tasks.running_keys()
        text = f"Working · {len(running)}" if running else "Idle"
        if text != self._worker_text:
            self._worker_text = text
            self.worker_label.configure(
                text=text, text_color=theme.CYAN if running else theme.MUTED
            )
        self._schedule_pump()

    def _handle_app_event(self, event: TaskEvent) -> None:
        if event.key == "app:health":
            if event.kind == KIND_RESULT:
                self._apply_health(event.payload or {})
            elif event.kind == KIND_ERROR:
                self._apply_health({"error": event.error})
        elif event.key == "app:profiles":
            if event.kind == KIND_RESULT:
                try:
                    profiles = list(event.payload or [])
                except TypeError:
                    profiles = []
                self.app_state.set_profiles(profiles)
                self.set_profile_count(len(profiles))
            elif event.kind == KIND_ERROR:
                self.set_profile_count(None)
                self.logger.debug("PROFILES", "Profile count unavailable.")
        elif event.kind == KIND_ERROR:
            self.logger.warning(
                "SYSTEM", "A background status check failed.", detail=event.error
            )

    def _apply_health(self, health: dict) -> None:
        self.app_state.set_health(health)
        error = str(health.get("error") or "")
        adapter = health.get("adapter")
        connected = health.get("connected")
        backend = str(health.get("backend") or "none")
        self.backend_label.configure(text=f"backend: {backend}")

        if error:
            self._connected = False
            self.adapter_badge.set("Wi-Fi unavailable", "error")
            self.set_adapter_status("Wi-Fi unavailable", connected=False)
            if not self._health_error_logged:
                self._health_error_logged = True
                self.logger.warning(
                    "SYSTEM", "Wi-Fi status check failed.", detail=error
                )
            return

        self._health_error_logged = False
        self._connected = bool(connected)
        if connected:
            self.adapter_badge.set(f"Connected · {connected}"[:40], "success")
            self.set_adapter_status(f"{connected} · connected", connected=True)
        elif adapter:
            self.adapter_badge.set(str(adapter)[:40], "neutral")
            self.set_adapter_status(f"{adapter} · ready", connected=False)
        else:
            self.adapter_badge.set("No Wi-Fi adapter", "warning")
            self.set_adapter_status("No Wi-Fi adapter", connected=False)

    def _health_worker(self, _context) -> dict:
        return self.services.manager.health()

    def _profiles_worker(self, _context) -> list:
        return self.services.profiles.list_profiles()

    def _schedule_health(self, delay_ms: int | None = None) -> None:
        if not self._health_enabled or self._closing:
            return
        self._later(delay_ms if delay_ms is not None else _HEALTH_INTERVAL_MS, self._health_tick)

    def _health_tick(self) -> None:
        if self._closing or not self._health_enabled:
            return
        self.refresh_health()
        self.refresh_profiles()
        self._schedule_health()

    def _schedule_pulse(self) -> None:
        self._later(900, self._pulse)

    def _pulse(self) -> None:
        if self._closing:
            return
        self._pulse_on = not self._pulse_on
        if self._connected:
            color = theme.SUCCESS if self._pulse_on else "#166534"
        else:
            color = theme.MUTED if self._pulse_on else theme.FAINT
        self.pulse_label.configure(text_color=color)
        self._schedule_pulse()

    # ------------------------------------------------------------------ shortcuts
    def _bind_shortcuts(self) -> None:
        for index in range(len(PAGES)):
            self.bind_all(
                f"<Control-Key-{index + 1}>",
                lambda _event, i=index: self.show_page(PAGES[i].key),
            )
        self.bind_all("<Control-r>", lambda _event: self.rescan())
        self.bind_all("<Control-R>", lambda _event: self.rescan())
        self.bind_all("<F5>", lambda _event: self.rescan())
        self.bind_all("<Control-f>", lambda _event: self._shortcut_action("search"))
        self.bind_all("<Control-F>", lambda _event: self._shortcut_action("search"))
        self.bind_all("<Control-q>", lambda _event: self.close())
        self.bind_all("<Escape>", self._on_escape)

    def rescan(self) -> None:
        view = self.current_view()
        handler = getattr(view, "rescan", None)
        if callable(handler):
            handler()
            return
        self.toast.show("Open Available Networks to scan for Wi-Fi.", kind="info")

    def _shortcut_action(self, action: str) -> None:
        view = self.current_view()
        handler = getattr(view, "on_shortcut", None)
        if callable(handler):
            try:
                handler(action)
            except Exception:
                self._log_ui_error("shortcut", self._current_key)

    def _on_escape(self, _event=None) -> None:
        view = self.current_view()
        handler = getattr(view, "on_shortcut", None)
        if callable(handler):
            try:
                if handler("escape"):
                    return
            except Exception:
                self._log_ui_error("shortcut", self._current_key)
        self.toast.hide()

    # ------------------------------------------------------------------ geometry
    def _apply_geometry(self, override: str | None) -> None:
        screen_w = max(800, self.winfo_screenwidth())
        screen_h = max(600, self.winfo_screenheight())
        width, height = DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT
        x, y = (screen_w - width) // 2, (screen_h - height) // 2

        text = (override or self.settings.window_geometry or "").strip()
        match = _GEOMETRY_RE.match(text)
        if match:
            width = max(MIN_WINDOW_WIDTH, min(int(match.group(1)), screen_w))
            height = max(MIN_WINDOW_HEIGHT, min(int(match.group(2)), screen_h))
            x = int(match.group(3))
            y = int(match.group(4))
            x = max(-(width - 180), min(x, screen_w - 180))
            y = max(0, min(y, screen_h - 180))
        else:
            width = min(width, screen_w - 40)
            height = min(height, screen_h - 80)
            x, y = max(0, (screen_w - width) // 2), max(0, (screen_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _save_window_state(self) -> None:
        try:
            if self.state() == "normal":
                geometry = self.geometry()
                if _GEOMETRY_RE.match(geometry):
                    self.settings.window_geometry = geometry
            self.settings.last_page = self._current_key or "dashboard"
            self._config_store.save(self.settings)
        except Exception as exc:
            self.logger.warning(
                "SYSTEM", "Could not save window preferences.", detail=str(exc)
            )

    # ------------------------------------------------------------------ lifecycle
    def _later(self, delay_ms: int, callback: Callable[[], None]) -> str:
        holder: dict[str, str] = {}

        def run() -> None:
            self._after_ids.discard(holder.get("id", ""))
            if not self._closing:
                callback()

        identifier = self.after(max(0, int(delay_ms)), run)
        holder["id"] = identifier
        self._after_ids.add(identifier)
        return identifier

    def report_callback_exception(self, exc, value, tb) -> None:
        detail = "".join(traceback.format_exception(exc, value, tb))
        self.logger.error("UI", "An interface callback failed.", detail=detail)
        try:
            self.toast.show(
                f"An interface error was caught: {type(value).__name__}. See Activity Logs.",
                kind="error",
                duration_ms=6000,
            )
        except Exception:
            pass

    def _log_ui_error(self, phase: str, key: str) -> None:
        self.logger.error(
            "UI",
            f"A page failed during {phase}.",
            detail=f"page={key}\n{traceback.format_exc(limit=4)}",
        )

    def report_callback_exception(self, exc, val, tb):  # type: ignore[override]
        # During shutdown, Tk/CTk may fire pending `after` callbacks after
        # widgets are destroyed. Ignore those noisy Tcl errors on exit.
        if getattr(self, "_closing", False):
            try:
                import tkinter as _tk

                if isinstance(val, _tk.TclError):
                    return
            except Exception:
                return
        super().report_callback_exception(exc, val, tb)

    def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            current = self.current_view
            if current is not None:
                current.on_hide()
        except Exception:
            pass
        for identifier in list(self._after_ids):
            try:
                self.after_cancel(identifier)
            except Exception:
                pass
        self._after_ids.clear()
        try:
            self.toast.hide()
        except Exception:
            pass
        try:
            self.clipboard.detach()
        except Exception:
            pass
        try:
            self.tasks.cancel_all()
            self.tasks.shutdown(timeout=2.0)
        except Exception:
            pass
        self._save_window_state()
        try:
            self.services.manager.close()
        except Exception:
            pass
        self.logger.log("SYSTEM", "Session ended.", status="info")
        try:
            self.logger.close()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
