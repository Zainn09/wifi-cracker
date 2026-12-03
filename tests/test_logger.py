"""Logger tests: redaction is the security-critical behaviour here."""

from __future__ import annotations

from pathlib import Path

from utils.logger import ActivityLogger, redact


def make_logger(tmp_path: Path, **kwargs) -> ActivityLogger:
    return ActivityLogger(log_dir=tmp_path, **kwargs)


def test_redact_common_credential_shapes():
    assert "hunter2" not in redact("password=hunter2")
    assert "hunter2" not in redact("Password: hunter2")
    assert "supersecret" not in redact("<keyMaterial>supersecret</keyMaterial>")
    assert "abc12345" not in redact("Key Content : abc12345")
    assert redact("scan completed") == "scan completed"


def test_file_and_buffer_never_contain_literal_secret(tmp_path):
    logger = make_logger(tmp_path)
    secret = "CorrectHorseBatteryStaple"
    logger.protect_secret(secret)
    logger.log("RECOVERY", f"key material {secret}", detail=f"password={secret}")
    logger.log("RECOVERY", f"retrieved {secret}")

    contents = (tmp_path / "wifi_explorer.log").read_text(encoding="utf-8")
    assert secret not in contents
    assert all(secret not in entry.as_line() for entry in logger.entries())
    logger.close()


def test_ring_buffer_is_bounded(tmp_path):
    logger = make_logger(tmp_path, max_entries=5)
    for index in range(10):
        logger.log("SCAN", f"item {index}")
    assert len(logger.entries()) == 5
    assert logger.entries()[-1].message == "item 9"
    logger.close()


def test_listener_receives_entry_and_errors_are_isolated(tmp_path):
    logger = make_logger(tmp_path)
    received = []
    logger.add_listener(received.append)
    logger.add_listener(lambda _entry: (_ for _ in ()).throw(RuntimeError("boom")))
    entry = logger.success("SCAN", "scan completed", detail="3 networks")
    assert received == [entry]
    assert entry.status == "success"
    logger.close()


def test_min_level_filters_debug(tmp_path):
    logger = make_logger(tmp_path, min_level="INFO")
    assert logger.debug("UI", "hidden") is None
    assert logger.log("UI", "shown") is not None
    logger.set_min_level("DEBUG")
    assert logger.debug("UI", "now shown") is not None
    logger.close()


def test_filters_category_and_search(tmp_path):
    logger = make_logger(tmp_path)
    logger.log("SCAN", "scan started")
    logger.log("PROFILES", "profiles loaded")
    logger.log("PROFILES", "permission error", level="ERROR")
    assert [e.message for e in logger.filter(category="profiles")] == [
        "profiles loaded",
        "permission error",
    ]
    assert [e.message for e in logger.filter(level="ERROR")] == ["permission error"]
    assert [e.message for e in logger.filter(search="started")] == ["scan started"]
    logger.close()


def test_export_and_clear(tmp_path):
    logger = make_logger(tmp_path)
    logger.log("SYSTEM", "one")
    logger.log("SYSTEM", "two")
    target = tmp_path / "export.txt"
    assert logger.export(target) == 2
    assert target.read_text(encoding="utf-8").count("\n") == 2
    logger.clear()
    assert logger.entries() == []
    assert (tmp_path / "wifi_explorer.log").read_text(encoding="utf-8") == ""
    logger.close()


def test_unknown_category_and_level_are_sanitised(tmp_path):
    logger = make_logger(tmp_path)
    entry = logger.log("NOT_A_CATEGORY", "hello", level="NOPE")
    assert entry is not None
    assert entry.category == "SYSTEM"
    assert entry.level == "INFO"
    logger.close()
