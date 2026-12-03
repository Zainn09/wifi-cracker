"""Entry point with platform, instance and crash guards.

Run with ``python main.py`` (inside the project virtual environment). The window
is created only after DPI awareness and the Windows check; every failure path
writes a redacted crash log and shows a dialog instead of dying silently.
"""

from __future__ import annotations

import argparse
import ctypes
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from config import APP_NAME, APP_VERSION
from utils import paths
from utils.logger import redact
from utils.windows_permissions import is_windows

_MUTEX_NAME = r"Local\WiFiExplorer.SingleInstance.v1"
_ERROR_ALREADY_EXISTS = 183
_mutex_handle: int | None = None


def _acquire_single_instance(name: str = _MUTEX_NAME) -> bool:
    """Create a named mutex. Returns False when another instance owns it."""
    global _mutex_handle
    if not is_windows():
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_bool,
            ctypes.c_wchar_p,
        ]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            return True  # fail open: a broken mutex must not block the app
        if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        _mutex_handle = handle
        return True
    except Exception:
        return True


def _release_single_instance() -> None:
    global _mutex_handle
    if _mutex_handle is None or not is_windows():
        return
    try:
        ctypes.windll.kernel32.CloseHandle(_mutex_handle)
    except Exception:
        pass
    _mutex_handle = None


def _write_crash_log(detail: str) -> Path | None:
    try:
        directory = paths.logs_dir(create=True)
        path = directory / "crash.log"
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"\n===== {stamp} =====\n{redact(detail)}\n")
        return path
    except Exception:
        return None


def _show_error(title: str, message: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        messagebox.showerror(title, message, parent=root)
        root.destroy()
    except Exception:
        print(f"{title}: {message}", file=sys.stderr)


def _install_crash_handlers() -> None:
    def handle_exception(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        path = _write_crash_log(detail)
        where = f"\n\nDetails were written to:\n{path}" if path else ""
        _show_error(
            f"{APP_NAME} — unexpected error",
            f"{exc_type.__name__}: {exc_value}{where}",
        )

    sys.excepthook = handle_exception

    def handle_thread(args: threading.ExceptHookArgs) -> None:
        if args.exc_type is SystemExit:
            return
        detail = "".join(
            traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)
        )
        _write_crash_log(f"Thread {getattr(args.thread, 'name', '?')} failed:\n{detail}")

    threading.excepthook = handle_thread


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="wifi-explorer",
        description=f"{APP_NAME} {APP_VERSION} — discover, recover and audit Wi-Fi "
        "on your own Windows machine.",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="print the version and exit",
    )
    parser.add_argument(
        "--page",
        choices=(
            "dashboard",
            "networks",
            "passwords",
            "generator",
            "audit",
            "logs",
            "settings",
            "about",
        ),
        help="open a specific page instead of the last one used",
    )
    parser.add_argument(
        "--geometry",
        metavar="WxH+X+Y",
        help="override the saved window geometry (for screenshots and support)",
    )
    parser.add_argument(
        "--allow-multiple",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.version:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0

    _install_crash_handlers()

    if not is_windows():
        _show_error(
            "Unsupported platform",
            f"{APP_NAME} uses the Windows WLAN API and runs only on Windows 10/11.",
        )
        return 2

    # DPI awareness must be set before the first Tk window exists.
    from ui.theme import enable_dpi_awareness

    enable_dpi_awareness()

    if not args.allow_multiple and not _acquire_single_instance():
        _show_error(
            f"{APP_NAME} is already running",
            "Look for the existing window in the taskbar. Only one instance can "
            "use the Wi-Fi adapter at a time.",
        )
        return 0

    app = None
    try:
        from ui.app import App

        app = App(start_page=args.page, geometry=args.geometry)
        if args.smoke:
            app.after(900, app.close)
        app.mainloop()
        return 0
    except Exception:
        detail = traceback.format_exc()
        path = _write_crash_log(detail)
        tail = f"\n\nDetails were written to:\n{path}" if path else ""
        _show_error(
            f"{APP_NAME} could not start",
            f"An unexpected error stopped the app from opening.{tail}",
        )
        return 1
    finally:
        if app is not None:
            try:
                app.close()
            except Exception:
                pass
        _release_single_instance()


if __name__ == "__main__":
    raise SystemExit(main())
