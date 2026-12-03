"""Credential masking and clipboard handling.

Secrets stay masked unless the user explicitly reveals them. Copied secrets are
cleared from the clipboard after a configurable delay.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

MASK = "••••••••"
MASK_STYLE = "masked"


class _ClipboardWidget(Protocol):
    def clipboard_clear(self) -> None: ...
    def clipboard_append(self, value: str) -> None: ...
    def update(self) -> None: ...
    def after(self, ms: int, func: Any) -> str: ...
    def after_cancel(self, identifier: str) -> None: ...


@dataclass(frozen=True)
class Secret:
    """Wrapper that makes accidental logging/display of a password visible in tests."""

    _value: str
    label: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self._value, str):
            raise TypeError("Secret value must be text")

    def reveal(self) -> str:
        return self._value

    def masked(self) -> str:
        return mask_secret(self._value, self.label)

    def __bool__(self) -> bool:
        return bool(self._value)

    def __len__(self) -> int:
        return len(self._value)

    def __str__(self) -> str:
        return self.masked()

    def __repr__(self) -> str:
        return f"Secret({MASK})"

    def __format__(self, spec: str) -> str:
        return format(self.masked(), spec)


def mask_secret(value: str, label: str = "") -> str:
    if not value:
        return "—"
    prefix = f"{label} " if label else ""
    return f"{prefix}{MASK}"


class ClipboardGuard:
    """Copies text through Tk and clears it again after N seconds.

    The widget is injected so this can be exercised without a real display.
    """

    def __init__(self, widget: _ClipboardWidget, clear_after_seconds: int = 30) -> None:
        self._widget = widget
        self.clear_after_seconds = clear_after_seconds
        self._timer: str | None = None
        self._last_copied: str | None = None

    def copy(self, value: str) -> None:
        if not value:
            return
        self._cancel_timer()
        self._widget.clipboard_clear()
        self._widget.clipboard_append(value)
        self._widget.update()
        self._last_copied = value
        if self.clear_after_seconds > 0:
            self._timer = self._widget.after(
                int(self.clear_after_seconds * 1000), self.clear_clipboard
            )

    def clear_clipboard(self) -> None:
        self._cancel_timer()
        try:
            self._widget.clipboard_clear()
            self._widget.update()
        except Exception:
            pass
        self._last_copied = None

    def detach(self) -> None:
        self._cancel_timer()
        self._last_copied = None

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            try:
                self._widget.after_cancel(self._timer)
            except Exception:
                pass
            self._timer = None
