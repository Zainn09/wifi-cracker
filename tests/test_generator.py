"""Generator counts, streaming and cancellation. No files leave the test temp dir."""

from __future__ import annotations

import itertools

import pytest

from core.combination_generator import (
    CHARSET_CUSTOM,
    CHARSET_DIGITS,
    CHARSET_LOWERCASE,
    GeneratorLimitError,
    GeneratorSettings,
)
from utils.threading_utils import TaskCancelled
from utils.validators import ValidationError


class RecordingContext:
    def __init__(self, cancel_after: int | None = None) -> None:
        self.cancel_after = cancel_after
        self.checks = 0
        self.events: list[tuple[str, int | None, int | None]] = []

    def check_cancelled(self) -> None:
        self.checks += 1
        if self.cancel_after is not None and self.checks >= self.cancel_after:
            raise TaskCancelled()

    def progress(self, message: str = "", *, current=None, total=None, **extra) -> None:
        self.events.append((message, current, total))


def test_estimate_matches_itertools():
    settings = GeneratorSettings(
        charsets=(CHARSET_LOWERCASE, CHARSET_DIGITS), min_length=1, max_length=2
    ).validated()
    expected = 36 + 36**2
    assert settings.estimate() == expected
    assert sum(1 for _ in settings.iter_candidates()) == expected


def test_fixed_length_overrides_range():
    fixed = GeneratorSettings(charsets=(CHARSET_DIGITS,), min_length=1, max_length=9, fixed_length=3)
    fixed.validated()
    assert list(fixed.lengths()) == [3]
    assert fixed.estimate() == 1000

    ranged = GeneratorSettings(charsets=(CHARSET_DIGITS,), min_length=1, max_length=3).validated()
    assert list(ranged.lengths()) == [1, 2, 3]


def test_prefix_suffix_and_exclusions():
    settings = GeneratorSettings(
        charsets=(CHARSET_DIGITS,),
        min_length=1,
        max_length=1,
        prefix="p",
        suffix="!",
        excludes=frozenset({"p5!"}),
    ).validated()
    candidates = list(settings.iter_candidates())
    assert candidates == ["p0!", "p1!", "p2!", "p3!", "p4!", "p6!", "p7!", "p8!", "p9!"]
    assert settings.estimate() == 10  # exclusion cannot be known without enumerating


def test_custom_charset_is_deduplicated():
    settings = GeneratorSettings(
        charsets=(CHARSET_CUSTOM,), custom_charset="aab", min_length=1, max_length=2
    ).validated()
    assert settings.characters() == "ab"
    assert settings.estimate() == 2 + 4
    assert len(list(settings.iter_candidates())) == 6


def test_exclude_chars_shrinks_alphabet():
    settings = GeneratorSettings(
        charsets=(CHARSET_DIGITS,), min_length=1, max_length=1, exclude_chars="0123"
    ).validated()
    assert settings.characters() == "456789"
    assert settings.estimate() == 6


def test_preview_is_limited_and_lazy():
    settings = GeneratorSettings(
        charsets=(CHARSET_LOWERCASE,), min_length=8, max_length=8
    ).validated()
    assert settings.estimate() > 200_000_000_000
    rows = settings.preview(5)
    assert len(rows) == 5
    assert rows[0] == "aaaaaaaa"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"charsets": ()},
        {"charsets": ("nope",)},
        {"charsets": (CHARSET_CUSTOM,), "custom_charset": ""},
        {"charsets": (CHARSET_DIGITS,), "min_length": 5, "max_length": 2},
        {"charsets": (CHARSET_DIGITS,), "min_length": 1, "max_length": 1, "exclude_chars": "0123456789"},
    ],
)
def test_invalid_settings_are_rejected(kwargs):
    settings = GeneratorSettings(**kwargs)
    if kwargs.get("exclude_chars") == "0123456789":
        settings.validated()
        with pytest.raises(ValidationError):
            settings.preview(1)
    else:
        with pytest.raises(ValidationError):
            settings.validated()


def test_export_writes_every_candidate(tmp_path):
    settings = GeneratorSettings(
        charsets=(CHARSET_DIGITS,), min_length=2, max_length=2
    ).validated()
    target = tmp_path / "candidates.txt"
    context = RecordingContext()

    written = settings.export(target, context=context)

    assert written == 100
    lines = target.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 100
    assert lines[0] == "00"
    assert lines[-1] == "99"
    assert context.events[-1][0] == "Export complete."
    assert not list(tmp_path.glob("*.tmp"))


def test_export_preflight_refuses_over_cap(tmp_path):
    settings = GeneratorSettings(
        charsets=(CHARSET_DIGITS,), min_length=2, max_length=2, max_candidates=50
    ).validated()
    assert settings.exceeds_limit() is True
    target = tmp_path / "too-many.txt"
    with pytest.raises(GeneratorLimitError):
        settings.export(target)
    assert not target.exists()


def test_export_respects_existing_file_and_overwrite(tmp_path):
    settings = GeneratorSettings(charsets=(CHARSET_DIGITS,), min_length=1, max_length=1).validated()
    target = tmp_path / "existing.txt"
    target.write_text("keep me\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        settings.export(target)
    assert target.read_text(encoding="utf-8") == "keep me\n"

    assert settings.export(target, overwrite=True) == 10
    assert target.read_text(encoding="utf-8").splitlines() == [str(i) for i in range(10)]


def test_export_cancel_leaves_no_partial_file(tmp_path):
    settings = GeneratorSettings(
        charsets=(CHARSET_DIGITS,), min_length=4, max_length=4
    ).validated()
    target = tmp_path / "cancelled.txt"
    context = RecordingContext(cancel_after=3)

    with pytest.raises(TaskCancelled):
        settings.export(target, context=context)

    assert not target.exists()
    assert list(tmp_path.iterdir()) == []


def test_iter_candidates_cancels():
    settings = GeneratorSettings(
        charsets=(CHARSET_DIGITS,), min_length=5, max_length=5
    ).validated()
    context = RecordingContext(cancel_after=2)
    with pytest.raises(TaskCancelled):
        list(settings.iter_candidates(context))


def test_estimate_cap_stops_early():
    settings = GeneratorSettings(
        charsets=(CHARSET_LOWERCASE, CHARSET_DIGITS), min_length=64, max_length=64
    ).validated()
    capped = settings.estimate(cap=1_000)
    assert capped > 1_000
    assert GeneratorSettings(
        charsets=(CHARSET_DIGITS,), min_length=2, max_length=2, max_candidates=10_000
    ).validated().exceeds_limit() is False
