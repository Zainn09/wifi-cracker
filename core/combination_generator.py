"""Lazy passphrase candidate generation.

The generator is a pure, offline component: it never touches the WLAN backend and
never knows a target. Candidates are produced with ``itertools.product`` so even
large spaces are streamed instead of materialised.
"""

from __future__ import annotations

import itertools
import os
import string
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from config import MAX_GENERATOR_CANDIDATES, PREVIEW_LINES
from utils.validators import (
    CANDIDATE_MAX_LENGTH,
    GENERATOR_MAX_LENGTH,
    ValidationError,
    validate_export_path,
    validate_length_settings,
)

CHARSET_LOWERCASE = "lowercase"
CHARSET_UPPERCASE = "uppercase"
CHARSET_DIGITS = "digits"
CHARSET_SYMBOLS = "symbols"
CHARSET_CUSTOM = "custom"

CHARSETS: dict[str, str] = {
    CHARSET_LOWERCASE: string.ascii_lowercase,
    CHARSET_UPPERCASE: string.ascii_uppercase,
    CHARSET_DIGITS: string.digits,
    CHARSET_SYMBOLS: "!@#$%^&*()-_=+[]{};:,.<>?/|~",
    CHARSET_CUSTOM: "",
}

DEFAULT_CHARSETS = (CHARSET_LOWERCASE, CHARSET_DIGITS)


class GeneratorLimitError(ValidationError):
    """The requested space exceeds the configured safety cap."""


@dataclass
class GeneratorSettings:
    charsets: tuple[str, ...] = DEFAULT_CHARSETS
    min_length: int = 8
    max_length: int = 10
    fixed_length: int | None = None
    prefix: str = ""
    suffix: str = ""
    custom_charset: str = ""
    exclude_chars: str = ""
    excludes: frozenset[str] = field(default_factory=frozenset)
    max_candidates: int = MAX_GENERATOR_CANDIDATES

    def validated(self) -> GeneratorSettings:
        names = tuple(dict.fromkeys(self.charsets or ()))
        if not names:
            raise ValidationError("Select at least one character set.")
        unknown = [name for name in names if name not in CHARSETS]
        if unknown:
            raise ValidationError(f"Unknown character set: {', '.join(unknown)}.")
        if CHARSET_CUSTOM in names and not self.custom_charset:
            raise ValidationError("Enter the custom characters to use.")

        low, high = validate_length_settings(self.min_length, self.max_length, self.fixed_length)
        if high > GENERATOR_MAX_LENGTH:
            raise ValidationError(f"Lengths must be at most {GENERATOR_MAX_LENGTH}.")

        prefix = self.prefix or ""
        suffix = self.suffix or ""
        for label, value in (("Prefix", prefix), ("Suffix", suffix)):
            if not isinstance(value, str):
                raise ValidationError(f"{label} must be text.")
            if any(ord(char) < 32 or ord(char) == 127 for char in value):
                raise ValidationError(f"{label} contains control characters.")
            if len(value) > CANDIDATE_MAX_LENGTH:
                raise ValidationError(f"{label} is too long.")
        if len(prefix) + high + len(suffix) > CANDIDATE_MAX_LENGTH:
            raise ValidationError(
                f"Prefix, password and suffix together exceed {CANDIDATE_MAX_LENGTH} characters."
            )

        excludes = frozenset(
            item
            for item in (str(value) for value in self.excludes)
            if item and item != ""
        )

        try:
            maximum = int(self.max_candidates)
        except (TypeError, ValueError) as exc:
            raise ValidationError("Candidate cap must be a whole number.") from exc
        if maximum < 1:
            raise ValidationError("Candidate cap must be at least 1.")
        maximum = min(maximum, MAX_GENERATOR_CANDIDATES)

        self.charsets = names
        self.min_length = low
        self.max_length = high
        self.fixed_length = low if low == high and self.fixed_length not in (None, "") else None
        self.prefix = prefix
        self.suffix = suffix
        self.excludes = excludes
        self.max_candidates = maximum
        return self

    # ------------------------------------------------------------------ charset
    def characters(self) -> str:
        """Merged, de-duplicated alphabet after excluding unwanted characters."""
        merged: list[str] = []
        seen: set[str] = set()
        for name in self.charsets:
            source = self.custom_charset if name == CHARSET_CUSTOM else CHARSETS[name]
            for char in source:
                if char in seen:
                    continue
                seen.add(char)
                merged.append(char)
        blocked = set(self.exclude_chars or "")
        return "".join(char for char in merged if char not in blocked)

    def lengths(self) -> range:
        if self.fixed_length is not None:
            return range(self.fixed_length, self.fixed_length + 1)
        return range(self.min_length, self.max_length + 1)

    # ------------------------------------------------------------------ counts
    def estimate(self, *, cap: int | None = None) -> int:
        """Upper-bound candidate count, stopping early once ``cap`` is exceeded."""
        alphabet = len(self.characters())
        if alphabet == 0:
            return 0
        limit = MAX_GENERATOR_CANDIDATES if cap is None else max(0, int(cap))
        total = 0
        for length in self.lengths():
            total += alphabet**length
            if cap is not None and total > limit:
                return total
        return total

    def exceeds_limit(self) -> bool:
        return self.estimate(cap=self.max_candidates) > self.max_candidates

    # ------------------------------------------------------------------ stream
    def iter_candidates(self, context=None):
        """Yield candidates lazily; honour cooperative cancellation if provided."""
        alphabet = self.characters()
        if not alphabet:
            raise ValidationError("The character set is empty after exclusions.")
        produced = 0
        for length in self.lengths():
            for combination in itertools.product(alphabet, repeat=length):
                if context is not None and produced % 2_000 == 0:
                    _check_cancelled(context)
                candidate = f"{self.prefix}{''.join(combination)}{self.suffix}"
                produced += 1
                if candidate in self.excludes:
                    continue
                yield candidate

    def preview(self, limit: int = PREVIEW_LINES, context=None) -> list[str]:
        wanted = max(0, int(limit))
        if wanted == 0:
            return []
        return list(itertools.islice(self.iter_candidates(context), wanted))

    # ------------------------------------------------------------------ export
    def export(self, path: str | Path, *, context=None, overwrite: bool = False) -> int:
        """Stream candidates to a text file and return the number written.

        The file is written to a sibling temp file and atomically moved into place,
        so a cancelled or failed export never leaves a partial dictionary behind.
        """
        _check_cancelled(context)
        count = self.estimate()
        if count > self.max_candidates:
            raise GeneratorLimitError(
                f"This space has {count:,} candidates, above the {self.max_candidates:,} "
                "safety cap. Narrow the charset or lengths, or raise the cap in Settings."
            )
        target = validate_export_path(path)
        if target.exists() and not overwrite:
            raise ValidationError(
                f"'{target.name}' already exists. Choose another name or allow overwriting."
            )

        directory = target.parent if str(target.parent) else Path(".")
        descriptor, temp_name = tempfile.mkstemp(
            prefix=f".{target.stem}-", suffix=".tmp", dir=directory
        )
        written = 0
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                for candidate in self.iter_candidates(context):
                    handle.write(candidate)
                    handle.write("\n")
                    written += 1
                    if written % 1_000 == 0:
                        _progress(context, written, count)
                        _check_cancelled(context)
            _check_cancelled(context)
            os.replace(temp_name, target)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
        _progress(context, written, count, done=True)
        return written


def _check_cancelled(context) -> None:
    check = getattr(context, "check_cancelled", None)
    if callable(check):
        check()


def _progress(context, current: int, total: int, *, done: bool = False) -> None:
    progress = getattr(context, "progress", None)
    if not callable(progress):
        return
    message = "Export complete." if done else f"Writing candidates… {current:,} / {total:,}"
    progress(message, current=current, total=total)
