# Changelog

All notable changes to WiFi Explorer. Format based on Keep a Changelog.

## [Unreleased]

### Added
- Project metadata: MIT license, pinned dependencies, pytest configuration.
- Package skeleton for `ui/`, `core/`, `utils/`, `tests/` and runtime folders.
- Atomic JSON configuration store with defaults merging, clamping and corrupt-file quarantine.
- Cross-platform path resolution for source and frozen builds.
- Config unit tests (10 passing).

### Security
- Runtime `data/config.json` and log files are git-ignored; no secrets are stored in config.
