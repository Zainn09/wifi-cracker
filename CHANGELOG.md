# Changelog

All notable changes to WiFi Explorer. Format based on Keep a Changelog.

## [Unreleased]

### Added
- Project metadata: MIT license, pinned dependencies, pytest configuration.
- Package skeleton for `ui/`, `core/`, `utils/`, `tests/` and runtime folders.
- Atomic JSON configuration store with defaults merging, clamping and corrupt-file quarantine.
- Cross-platform path resolution for source and frozen builds.
- Config unit tests (10 passing).
- Redacting activity logger with bounded memory buffer, rotating file and live listeners.
- SSID/passphrase/length/BSSID/file validators with unit tests.
- Credential masking (`Secret`), clipboard copy with automatic clearing and test double.
- Cancellable, single-flight background task runner with a UI event queue.
- Windows platform/permission detection helpers.

### Security
- Runtime `data/config.json` and log files are git-ignored; no secrets are stored in config.
- Logger masks `password`, `keyMaterial`, `Key Content` and registered literal secrets; tests assert no secret reaches disk or the buffer.
