"""Dictionary pipeline tests with small temp files."""

from __future__ import annotations

import pytest

from core.dictionary_manager import DictionaryManager
from utils.threading_utils import TaskCancelled
from utils.validators import ValidationError


class CancellingContext:
    def __init__(self, cancel_after: int) -> None:
        self.cancel_after = cancel_after
        self.checks = 0
        self.events: list[str] = []

    def check_cancelled(self) -> None:
        self.checks += 1
        if self.checks >= self.cancel_after:
            raise TaskCancelled()

    def progress(self, message: str = "", **kwargs) -> None:
        self.events.append(message)


def test_clean_removes_duplicates_blanks_invalid_and_filters(tmp_path):
    source = tmp_path / "raw.txt"
    source.write_bytes(
        b"alpha\nbeta\nalpha\n\nbad\x00key\nab\ntoolong\nabcd\n"
    )
    target = tmp_path / "clean.txt"

    result = DictionaryManager().clean(source, target, min_length=3, max_length=5)

    assert target.read_text(encoding="utf-8").splitlines() == ["alpha", "beta", "abcd"]
    stats = result.stats
    assert stats.total_lines == 8
    assert stats.accepted == 3
    assert stats.duplicates_removed == 1
    assert stats.blank_removed == 1
    assert stats.invalid_removed == 1
    assert stats.too_short_removed == 1
    assert stats.too_long_removed == 1
    assert result.output_path == target
    assert result.ok is True


def test_utf8_bom_and_non_ascii_candidates(tmp_path):
    source = tmp_path / "utf8.txt"
    source.write_bytes("pässwörd\n".encode("utf-8-sig"))

    result = DictionaryManager().inspect(source)
    assert result.stats.encoding == "utf-8-sig"
    assert result.preview == ["pässwörd"]


def test_cp1252_fallback(tmp_path):
    source = tmp_path / "legacy.txt"
    source.write_bytes(b"caf\xe9\nna\xefve\n")

    result = DictionaryManager().inspect(source)
    assert result.stats.encoding == "cp1252"
    assert result.preview == ["café", "naïve"]


def test_preview_is_limited_and_inspect_writes_nothing(tmp_path):
    source = tmp_path / "many.txt"
    source.write_bytes(b"".join(f"candidate-{index:04d}\n".encode() for index in range(50)))

    result = DictionaryManager().inspect(source, preview_limit=5)
    assert len(result.preview) == 5
    assert result.output_path is None
    assert result.stats.accepted == 50
    assert sorted(path.name for path in tmp_path.iterdir()) == ["many.txt"]


def test_clean_refuses_to_overwrite_without_flag(tmp_path):
    source = tmp_path / "raw.txt"
    source.write_bytes(b"alpha\n")
    target = tmp_path / "out.txt"
    target.write_bytes(b"keep\n")

    with pytest.raises(ValidationError):
        DictionaryManager().clean(source, target)
    assert target.read_text(encoding="utf-8") == "keep\n"

    DictionaryManager().clean(source, target, overwrite=True)
    assert target.read_text(encoding="utf-8") == "alpha\n"


def test_clean_rejects_bad_range(tmp_path):
    source = tmp_path / "raw.txt"
    source.write_bytes(b"alpha\n")
    with pytest.raises(ValidationError):
        DictionaryManager().clean(source, tmp_path / "out.txt", min_length=10, max_length=2)


def test_clean_rejects_missing_and_empty_files(tmp_path):
    with pytest.raises(ValidationError):
        DictionaryManager().inspect(tmp_path / "missing.txt")
    empty = tmp_path / "empty.txt"
    empty.write_bytes(b"")
    with pytest.raises(ValidationError):
        DictionaryManager().inspect(empty)


def test_clean_cancel_leaves_no_partial_output(tmp_path):
    source = tmp_path / "big.txt"
    source.write_bytes(b"".join(f"pass-{index:05d}\n".encode() for index in range(5000)))
    target = tmp_path / "big-clean.txt"
    context = CancellingContext(cancel_after=2)

    with pytest.raises(TaskCancelled):
        DictionaryManager().clean(source, target, context=context)

    assert not target.exists()
    assert sorted(path.name for path in tmp_path.iterdir()) == ["big.txt"]


def test_trims_whitespace_and_keeps_first_occurrence(tmp_path):
    source = tmp_path / "raw.txt"
    source.write_bytes(b"  alpha  \nalpha\nALPHA\n")
    target = tmp_path / "out.txt"

    DictionaryManager().clean(source, target)

    assert target.read_text(encoding="utf-8").splitlines() == ["alpha", "ALPHA"]
