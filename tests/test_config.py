"""Configuration store behaviour: defaults, validation, atomicity, corruption."""

from __future__ import annotations

import json

import pytest

from config import DEFAULT_CONFIG, AppConfig
from utils.config_store import ConfigStore


def test_missing_file_returns_defaults(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    config = store.load()
    assert isinstance(config, AppConfig)
    assert config.to_dict() == DEFAULT_CONFIG
    assert store.last_error is None


def test_roundtrip_preserves_values(tmp_path):
    path = tmp_path / "nested" / "config.json"
    store = ConfigStore(path)
    config = AppConfig(scan_interval_seconds=120, auto_scan=True, clipboard_clear_seconds=15)
    store.save(config)
    loaded = store.load()
    assert loaded.scan_interval_seconds == 120
    assert loaded.auto_scan is True
    assert loaded.clipboard_clear_seconds == 15
    assert path.exists()


def test_invalid_values_are_clamped_and_unknown_keys_ignored(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "scan_interval_seconds": 1,
                "clipboard_clear_seconds": "nope",
                "log_level": "VERBOSE",
                "appearance": "neon",
                "last_page": "../etc/passwd",
                "not_a_real_key": 42,
                "version": "banana",
            }
        ),
        encoding="utf-8",
    )
    config = ConfigStore(path).load()
    assert config.scan_interval_seconds == 15
    assert config.clipboard_clear_seconds == 30
    assert config.log_level == "INFO"
    assert config.appearance == "dark"
    assert config.last_page == "dashboard"
    assert config.version == 1
    assert not hasattr(config, "not_a_real_key")


@pytest.mark.parametrize("payload", ["{not json", "[]", '"text"', "null"])
def test_corrupt_config_is_quarantined(tmp_path, payload):
    path = tmp_path / "config.json"
    path.write_text(payload, encoding="utf-8")
    store = ConfigStore(path)
    config = store.load()
    assert config.to_dict() == DEFAULT_CONFIG
    assert store.last_error
    assert not path.exists()
    assert path.with_suffix(".json.corrupt").exists()


def test_save_is_atomic_and_leaves_no_temp_files(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    config = AppConfig()
    for _ in range(3):
        store.save(config)
    leftovers = [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []
    assert json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))["version"] == 1


def test_copy_is_independent(tmp_path):
    config = AppConfig()
    clone = config.copy()
    clone.auto_scan = True
    assert config.auto_scan is False


def test_reset_writes_defaults(tmp_path):
    path = tmp_path / "config.json"
    store = ConfigStore(path)
    store.save(AppConfig(auto_scan=True))
    reset = store.reset()
    assert reset.auto_scan is False
    assert store.load().to_dict() == DEFAULT_CONFIG
