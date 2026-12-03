"""Validators keep malformed or dangerous input out of the services."""

from __future__ import annotations

import pytest

from utils.validators import (
    ValidationError,
    sanitize_filename,
    validate_bssid,
    validate_export_path,
    validate_import_file,
    validate_length_settings,
    validate_password_candidate,
    validate_profile_name,
    validate_ssid,
    validate_wpa_key,
)


def test_ssid_rules():
    assert validate_ssid("Home Wi-Fi") == "Home Wi-Fi"
    assert validate_ssid("", allow_hidden=True) == ""
    with pytest.raises(ValidationError):
        validate_ssid("")
    with pytest.raises(ValidationError):
        validate_ssid("bad\nname")
    with pytest.raises(ValidationError):
        validate_ssid("x" * 33)
    assert validate_ssid("x" * 32) == "x" * 32


def test_wpa_key_rules():
    assert validate_wpa_key("12345678") == "12345678"
    assert validate_wpa_key("a" * 63) == "a" * 63
    assert validate_wpa_key("a" * 64) == "a" * 64
    valid_hex = "0123456789abcdef" * 4
    assert validate_wpa_key(valid_hex) == valid_hex
    for bad in ("", "short", "x" * 65, "héllo12345", "tab\tkey123"):
        with pytest.raises(ValidationError):
            validate_wpa_key(bad)


def test_length_settings():
    assert validate_length_settings(4, 8) == (4, 8)
    assert validate_length_settings(4, 8, 6) == (6, 6)
    with pytest.raises(ValidationError):
        validate_length_settings(9, 3)
    with pytest.raises(ValidationError):
        validate_length_settings(0, 4)
    with pytest.raises(ValidationError):
        validate_length_settings(1, 65)
    with pytest.raises(ValidationError):
        validate_length_settings(1, 2, "abc")


def test_bssid_and_profile_name():
    assert validate_bssid("aa:bb:cc:dd:ee:ff") == "AA:BB:CC:DD:EE:FF"
    with pytest.raises(ValidationError):
        validate_bssid("aa-bb-cc")
    assert validate_profile_name("My Network") == "My Network"
    with pytest.raises(ValidationError):
        validate_profile_name("   ")
    with pytest.raises(ValidationError):
        validate_profile_name("bad\x00name")


def test_candidate_rules():
    assert validate_password_candidate("plain text pass") == "plain text pass"
    with pytest.raises(ValidationError):
        validate_password_candidate("")
    with pytest.raises(ValidationError):
        validate_password_candidate("a\x00b")
    with pytest.raises(ValidationError):
        validate_password_candidate("x" * 257)


def test_import_file_rules(tmp_path):
    good = tmp_path / "words.txt"
    good.write_text("alpha\nbeta\n", encoding="utf-8")
    assert validate_import_file(good, max_bytes=1024) == good
    with pytest.raises(ValidationError):
        validate_import_file(tmp_path / "missing.txt", max_bytes=1024)
    with pytest.raises(ValidationError):
        validate_import_file(good, max_bytes=1)
    bad_suffix = tmp_path / "words.csv"
    bad_suffix.write_text("a", encoding="utf-8")
    with pytest.raises(ValidationError):
        validate_import_file(bad_suffix, max_bytes=1024)
    target_dir = tmp_path / "dir.txt"
    target_dir.mkdir()
    with pytest.raises(ValidationError):
        validate_import_file(target_dir, max_bytes=1024)


def test_export_path_rules(tmp_path):
    assert validate_export_path(tmp_path / "out").suffix == ".txt"
    assert validate_export_path(tmp_path / "out.csv", default_suffix=".csv").suffix == ".csv"
    with pytest.raises(ValidationError):
        validate_export_path(tmp_path / "out.doc")


def test_sanitize_filename():
    assert sanitize_filename("My Network / 5G") == "My-Network-5G"
    assert sanitize_filename("///") == "wifi-explorer"
