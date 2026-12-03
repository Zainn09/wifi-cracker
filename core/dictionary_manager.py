"""Streaming dictionary import, clean-up, de-duplication and export.

The pipeline reads a file line by line, trims whitespace, discards blanks,
control characters and out-of-range entries, removes duplicates with a compact
hash set, and streams the survivors to disk. It never keeps the whole dictionary
in memory and never uploads anything.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from config import MAX_DICTIONARY_BYTES, PREVIEW_LINES
from utils.validators import (
    CANDIDATE_MAX_LENGTH,
    ValidationError,
    validate_export_path,
    validate_import_file,
    validate_password_candidate,
)

_DETECT_BYTES = 256 * 1024
_PROGRESS_EVERY = 2_000


@dataclass
class DictionaryStats:
    total_lines: int = 0
    accepted: int = 0
    duplicates_removed: int = 0
    blank_removed: int = 0
    invalid_removed: int = 0
    too_short_removed: int = 0
    too_long_removed: int = 0
    encoding: str = "utf-8"

    @property
    def removed(self) -> int:
        return (
            self.duplicates_removed
            + self.blank_removed
            + self.invalid_removed
            + self.too_short_removed
            + self.too_long_removed
        )

    @property
    def summary(self) -> str:
        return (
            f"{self.accepted:,} kept · {self.removed:,} removed "
            f"({self.duplicates_removed:,} duplicates, {self.blank_removed:,} blank, "
            f"{self.invalid_removed:,} invalid, {self.too_short_removed:,} short, "
            f"{self.too_long_removed:,} long)"
        )


@dataclass
class DictionaryResult:
    stats: DictionaryStats
    output_path: Path | None = None
    preview: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.stats.accepted > 0


class DictionaryManager:
    def inspect(
        self,
        path: str | Path,
        *,
        context=None,
        preview_limit: int = PREVIEW_LINES,
        min_length: int = 1,
        max_length: int = CANDIDATE_MAX_LENGTH,
        trim: bool = True,
    ) -> DictionaryResult:
        """Analyse a file without writing anything."""
        return self._process(
            path,
            output=None,
            context=context,
            overwrite=False,
            preview_limit=preview_limit,
            min_length=min_length,
            max_length=max_length,
            trim=trim,
        )

    def clean(
        self,
        path: str | Path,
        output: str | Path,
        *,
        context=None,
        overwrite: bool = False,
        preview_limit: int = 0,
        min_length: int = 1,
        max_length: int = CANDIDATE_MAX_LENGTH,
        trim: bool = True,
    ) -> DictionaryResult:
        """Write the cleaned, de-duplicated dictionary atomically."""
        return self._process(
            path,
            output=output,
            context=context,
            overwrite=overwrite,
            preview_limit=preview_limit,
            min_length=min_length,
            max_length=max_length,
            trim=trim,
        )

    # ------------------------------------------------------------------ pipeline
    def _process(
        self,
        path: str | Path,
        *,
        output: str | Path | None,
        context,
        overwrite: bool,
        preview_limit: int,
        min_length: int,
        max_length: int,
        trim: bool,
    ) -> DictionaryResult:
        _check_cancelled(context)
        source = validate_import_file(
            path, max_bytes=MAX_DICTIONARY_BYTES, suffixes=(".txt", ".lst", ".dict")
        )
        low, high = _validated_range(min_length, max_length)
        preview_target = max(0, int(preview_limit))

        target: Path | None = None
        temp_name: str | None = None
        handle = None
        if output is not None:
            target = validate_export_path(output)
            if target.exists() and not overwrite:
                raise ValidationError(
                    f"'{target.name}' already exists. Choose another name or allow overwriting."
                )
            directory = target.parent if str(target.parent) else Path(".")
            descriptor, temp_name = tempfile.mkstemp(
                prefix=f".{target.stem}-", suffix=".tmp", dir=directory
            )
            handle = os.fdopen(descriptor, "w", encoding="utf-8", newline="\n")

        stats = DictionaryStats(encoding=_detect_encoding(source))
        seen: set[bytes] = set()
        preview: list[str] = []

        try:
            with source.open("r", encoding=stats.encoding, errors="strict", newline=None) as reader:
                for raw_line in reader:
                    stats.total_lines += 1
                    if stats.total_lines % _PROGRESS_EVERY == 0:
                        _progress(context, stats)
                        _check_cancelled(context)
                    candidate = raw_line.strip() if trim else raw_line.rstrip("\r\n")
                    if not candidate:
                        stats.blank_removed += 1
                        continue
                    try:
                        validate_password_candidate(candidate)
                    except ValidationError:
                        stats.invalid_removed += 1
                        continue
                    length = len(candidate)
                    if length < low:
                        stats.too_short_removed += 1
                        continue
                    if length > high:
                        stats.too_long_removed += 1
                        continue
                    digest = hashlib.blake2b(
                        candidate.encode("utf-8"), digest_size=16
                    ).digest()
                    if digest in seen:
                        stats.duplicates_removed += 1
                        continue
                    seen.add(digest)
                    stats.accepted += 1
                    if preview_target and len(preview) < preview_target:
                        preview.append(candidate)
                    if handle is not None:
                        handle.write(candidate)
                        handle.write("\n")
            _check_cancelled(context)
            if handle is not None:
                handle.flush()
                os.fsync(handle.fileno())
                handle.close()
                handle = None
                assert temp_name is not None and target is not None
                os.replace(temp_name, target)
                temp_name = None
        except BaseException:
            if handle is not None:
                try:
                    handle.close()
                except OSError:
                    pass
            if temp_name is not None:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
            raise

        _progress(context, stats, done=True)
        return DictionaryResult(stats=stats, output_path=target, preview=preview)


def _validated_range(minimum: int, maximum: int) -> tuple[int, int]:
    try:
        low = int(minimum)
        high = int(maximum)
    except (TypeError, ValueError) as exc:
        raise ValidationError("Length filters must be whole numbers.") from exc
    if low < 1:
        low = 1
    if high > CANDIDATE_MAX_LENGTH:
        high = CANDIDATE_MAX_LENGTH
    if low > high:
        raise ValidationError("Minimum length cannot exceed maximum length.")
    return low, high


def _detect_encoding(path: Path) -> str:
    with path.open("rb") as handle:
        sample = handle.read(_DETECT_BYTES)
    if sample.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    for encoding in ("utf-8", "cp1252", "latin-1"):
        try:
            sample.decode(encoding)
        except UnicodeDecodeError:
            continue
        return encoding
    return "latin-1"


def _check_cancelled(context) -> None:
    check = getattr(context, "check_cancelled", None)
    if callable(check):
        check()


def _progress(context, stats: DictionaryStats, *, done: bool = False) -> None:
    progress = getattr(context, "progress", None)
    if not callable(progress):
        return
    message = (
        f"Cleaned {stats.accepted:,} candidates."
        if done
        else f"Reading… {stats.total_lines:,} lines, {stats.accepted:,} kept"
    )
    progress(message, current=stats.total_lines)
