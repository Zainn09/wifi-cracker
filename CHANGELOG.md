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
- Native Windows WLAN API backend (ctypes): adapter enumeration, fresh scan, BSSID/channel/
  frequency merge, current connection, profile listing and plaintext key retrieval, plus
  set/delete/connect primitives for gated verification.
- Backend Protocol with a deterministic in-memory fake used by tests.
- `netsh` fallback backend with windowless argv-only subprocess calls and locale-tolerant decoding.
- `NetworkManager` picks the native backend first, falls back to `netsh`, tracks the preferred
  adapter and exposes connection/profile/scan operations plus a non-throwing health snapshot.
- `ScanService` normalises scan output: one row per BSSID, strongest duplicate wins with missing
  fields backfilled, connected network first, hidden SSIDs labelled, 15 s auto-scan floor,
  cooperative cancellation and cached-result reporting.
- `SavedProfileService` lists this user's Windows profiles with connected-first ordering,
  normalised security metadata, lookup and summary counts (no credentials).
- `PasswordRecoveryService` fetches one profile key on demand, returns it only inside a masked
  `Secret`, maps Windows failures to actionable statuses and never caches or logs the value.
- `GeneratorSettings` builds de-duplicated alphabets from character-set toggles, validates
  fixed/range lengths, prefix/suffix and exclusions, and estimates spaces with an early cap.
- Generator export streams in UTF-8 with newline writes, emits progress every 1,000 lines,
  enforces the candidate cap before touching disk and atomically replaces the target so a
  cancelled export leaves no partial file.
- `DictionaryManager` inspects and cleans dictionaries line by line with encoding detection,
  trimming, validation, length filters and compact-hash de-duplication; exports are atomic and
  cancellable with per-thousand-line progress.
- `AuthorizationManager` gates the one live attempt behind exact SSID typing, ownership/scope
  attestation and a 30-minute single-use token, plus a 5-per-10-minute budget and 30 s cooldown.
- `OfflineAuditor` scores candidates heuristically (length, classes, common/sequence/repeat
  penalties), streams with cancellation and returns counts plus policy recommendations. It holds
  no backend reference and cannot attempt authentication.
- `LiveVerifier` spends one authorization token, refuses if already connected to the target,
  creates a uniquely named temporary profile, polls for association, and always disconnects and
  deletes the profile in `finally`; candidates never enter logs or reports unmasked.
- Dark visual system in `ui/theme.py`: shared palette, Segoe/Cascadia font roles, icon font
  fallback, per-monitor DPI awareness, and a full dark ttk style for Treeview, scrollbars,
  comboboxes, entries and progress bars.
- Shared widgets: `Card`/`StatCard`, active-state `NavButton`, dot `Badge`, auto-hiding `Toast`,
  `EmptyState`, cancellable `ProgressRow` and a sortable zebra-striped `DataTable` built on
  `ttk.Treeview` for large network/profile/log lists.
- Application shell with 232 px sidebar, lazy page router (Ctrl+1…8), live top-bar adapter chip
  and pulse, full-width status bar, 90 ms task-queue pump, 8 s non-blocking health/profile
  refresh, toast notifications, geometry/last-page persistence and clean shutdown.
- `main.py` entrypoint: Windows guard, per-session single-instance mutex, DPI setup before Tk,
  redacted crash log plus error dialog, `--page`/`--geometry`/`--version`, and guaranteed
  task-cancel/backend-close/window-state save on exit.
- Dashboard with four live metric cards (connection, nearby networks, saved profiles, open-network
  warning), four quick-action tiles and a rolling, colour-coded recent-activity feed.
- Available Networks explorer: sortable zebra table (one row per BSSID), live text filter,
  scan/cancel with progress, cached-result awareness, 15 s-floor auto-refresh, adapter label and
  a detail panel with security badges, open-network warning and copy actions.
- Saved Passwords page: metadata-only profile table, on-demand single-key recovery, masked
  value with explicit reveal, clipboard copy with auto-clear, per-profile error messages and
  secrets dropped from memory whenever the page is left.
- Password Generator page: charset/affix/exclusion controls, range or fixed lengths, live
  upper-bound estimate with cap enforcement, 200-line preview, and streamed export with
  overwrite/large-file confirmations, determinate progress and cancellation.
- Dictionary tab inside the generator: file picker (.txt/.lst/.dict, 200 MB cap), length filters,
  trim toggle, non-destructive Inspect, streaming Clean & export to an atomic output file,
  live cleaning report (duplicates/blank/invalid/short/long/encoding), 200-line preview,
  progress and cancellation.
- Authorized Security Audit page: target picker from the latest scan or manual SSID/BSSID,
  offline/live mode switch, exact-SSID typing plus ownership, single-shot and disconnect
  attestations, candidate-source selection (generator or dictionary), one-time token limits,
  offline scoring results, verified-passphrase reveal/copy and automatic candidate/token cleanup
  when leaving the page.
- Modal audit report window: status badge, target details, analyzed/valid/weak/invalid metrics,
  duration and timestamps, recommendations, cleanup warnings, masked verified credential with
  explicit reveal/copy, clipboard-safe summary export and Escape/Close handling.
- Activity Logs page: live, pausable, secret-redacted table with free-text, category and level
  filters, full-entry detail, copy, confirmed clear (memory + file) and filtered text export.
- Settings page: auto-refresh and interval, log level, clipboard clear timeout, large-export
  confirmation, local file locations, atomic save with runtime application and confirmed reset;
  live views re-read preferences without a restart.
- About page: version/hero, four-workflow summary, enforced safety model, explicit out-of-scope
  list, live environment/diagnostic details, MIT license viewer and credential-free diagnostic
  copy.

### Security
- Runtime `data/config.json` and log files are git-ignored; no secrets are stored in config.
- Logger masks `password`, `keyMaterial`, `Key Content` and registered literal secrets; tests assert no secret reaches disk or the buffer.
