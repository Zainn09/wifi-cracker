"""Masking and clipboard-guard tests (no real Tk required)."""

from __future__ import annotations

from utils.security import MASK, ClipboardGuard, Secret, mask_secret


class FakeClipboard:
    def __init__(self) -> None:
        self.value = ""
        self.timers = {}
        self._next = 0

    def clipboard_clear(self) -> None:
        self.value = ""

    def clipboard_append(self, value: str) -> None:
        self.value += value

    def update(self) -> None:
        pass

    def after(self, ms: int, func) -> str:
        self._next += 1
        identifier = f"timer-{self._next}"
        self.timers[identifier] = (ms, func)
        return identifier

    def after_cancel(self, identifier: str) -> None:
        self.timers.pop(identifier, None)

    def fire(self) -> None:
        _ms, func = next(iter(self.timers.values()))
        func()


def test_mask_secret():
    assert mask_secret("hunter2") == MASK
    assert mask_secret("") == "—"
    assert mask_secret("hunter2", "Saved key") == f"Saved key {MASK}"


def test_secret_never_str_reveals():
    secret = Secret("hunter2")
    assert str(secret) == MASK
    assert repr(secret) == f"Secret({MASK})"
    assert f"{secret}" == MASK
    assert secret.reveal() == "hunter2"
    assert bool(secret) is True
    assert bool(Secret("")) is False
    assert len(secret) == 7


def test_clipboard_copies_and_auto_clears():
    widget = FakeClipboard()
    guard = ClipboardGuard(widget, clear_after_seconds=30)
    guard.copy("s3cret-pass")
    assert widget.value == "s3cret-pass"
    assert len(widget.timers) == 1
    assert list(widget.timers.values())[0][0] == 30_000
    widget.fire()
    assert widget.value == ""
    assert widget.timers == {}


def test_clipboard_zero_disables_timer():
    widget = FakeClipboard()
    guard = ClipboardGuard(widget, clear_after_seconds=0)
    guard.copy("abc")
    assert widget.value == "abc"
    assert widget.timers == {}


def test_new_copy_cancels_previous_timer():
    widget = FakeClipboard()
    guard = ClipboardGuard(widget, clear_after_seconds=15)
    guard.copy("first")
    guard.copy("second")
    assert widget.value == "second"
    assert len(widget.timers) == 1


def test_clear_and_detach_are_safe_without_copy():
    widget = FakeClipboard()
    guard = ClipboardGuard(widget, clear_after_seconds=10)
    guard.clear_clipboard()
    guard.detach()
    assert widget.value == ""
