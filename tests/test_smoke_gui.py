"""Smoke test: app shell can navigate all primary pages with a fake backend."""

from __future__ import annotations

import os
import sys

import pytest

# Ensure the project root is importable when tests run from different cwd.
ROOT = os.path.dirname(os.path.dirname(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.backend import FakeWlanBackend
from core.network_manager import NetworkManager
from ui.app import PAGES, App


@pytest.fixture
def app(tmp_path, monkeypatch):
    # Keep config/log side effects inside a temp directory.
    monkeypatch.setenv("WIFI_EXPLORER_HOME", str(tmp_path))
    try:
        import customtkinter  # noqa: F401
    except Exception as exc:
        pytest.skip(f"customtkinter not available: {exc}")

    try:
        import tkinter as tk

        root = tk.Tk()
        root.destroy()
    except Exception as exc:
        pytest.skip(f"Tk display not available: {exc}")

    backend = FakeWlanBackend()
    manager = NetworkManager(backend=backend)
    application = App(manager=manager)
    yield application
    try:
        application.close()
    except Exception:
        try:
            application.destroy()
        except Exception:
            pass


def test_navigate_all_pages_smoke(app):
    visited = []
    for spec in PAGES:
        app.show_page(spec.key)
        app.update_idletasks()
        app.update()
        current = app.current_view
        assert current is not None
        visited.append(spec.key)

    assert visited == [spec.key for spec in PAGES]
    # Exercise a refresh pass on the shared-state views.
    app.show_page("dashboard")
    app.update()
    app.show_page("networks")
    app.update()
    app.show_page("passwords")
    app.update()

