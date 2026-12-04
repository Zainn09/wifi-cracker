# WiFi Explorer — Task Ledger

Live implementation tracker. Every commit checks off exactly the task(s) it completes.
Full design rationale: `docs/ARCHITECTURE.md` · Rules and limits: `docs/SECURITY.md`.

- **Status:** in progress
- **Completed:** 57 / 59 tasks
- **Last updated:** 2026-12-04

Legend: `[ ]` pending · `[~]` in progress · `[x]` done · `[!]` blocked

## M0 — Bootstrap
- [x] T00 Create `.venv` and install `customtkinter==5.2.2`, `pytest==8.3.3`
- [x] T01 `.gitignore`, MIT `LICENSE`, requirements, `pyproject.toml` — `chore: bootstrap project metadata`
- [x] T02 Package skeleton (`ui/`, `core/`, `utils/`, `tests/`, assets, data, logs) — `chore: create package skeleton`
- [x] T03 `utils/paths.py`, `utils/config_store.py`, `config.py`, `data/config.example.json` — `feat(config): add resilient JSON config store`
- [x] T04 `tests/test_config.py` green — `test(config): cover config store`
- [x] T05 `TASKS.md`, `CHANGELOG.md`, `docs/ARCHITECTURE.md` seed — `docs: add task ledger and architecture notes`

## M1 — Utilities
- [x] T06 `utils/logger.py` ring buffer + rotating file + redaction — `feat(logging): add redacting activity logger`
- [x] T07 `tests/test_logger.py` proves secrets never persist — `test(logging): prove secrets are redacted`
- [x] T08 `utils/validators.py` SSID/key/length/BSSID/file validation — `feat(utils): add input validators`
- [x] T09 `tests/test_validators.py` — `test(utils): cover validators`
- [x] T10 `utils/security.py` masking + timed clipboard — `feat(security): add masking and safe clipboard`
- [x] T11 `utils/threading_utils.py` cancellable single-flight task runner — `feat(threading): add cancellable task runner`
- [x] T12 `tests/test_threading.py` duplicate/cancel/shutdown paths — `test(threading): cover task runner`
- [x] T13 `utils/windows_permissions.py` OS guard, admin detection, capability report — `feat(platform): add Windows permission helpers`

## M2 — WLAN backend and scanning
- [x] T14 `core/models.py` dataclasses and enums — `feat(core): add domain models`
- [x] T15 `core/backend.py` protocol + fake backend — `feat(core): define WLAN backend contract and fake`
- [x] T16 `core/wlan_api.py` ctypes bindings: interfaces, scan, BSS, current connection — `feat(wlan): bind native Windows WLAN API`
- [x] T17 `core/wlan_api.py` profiles, plaintext key, set/delete/connect — `feat(wlan): add profile and connection operations`
- [x] T18 `core/netsh_backend.py` fallback parser — `feat(wlan): add netsh fallback backend`
- [x] T19 `core/network_manager.py` adapter/backend health — `feat(wlan): add adapter and connection manager`
- [x] T20 `core/wifi_scanner.py` merge/dedupe/sort/hidden/throttle/cancel — `feat(scan): implement network scan service`
- [x] T21 `tests/test_scanner.py` mocked merge/sort/hidden/cancel — `test(scan): cover scan service with mocks`
- [x] T22 `core/saved_profiles.py` enumerate + security metadata — `feat(profiles): enumerate saved Wi-Fi profiles`
- [x] T23 `core/password_recovery.py` safe per-profile retrieval — `feat(profiles): add safe password retrieval`
- [x] T24 `tests/test_password_recovery.py` success/denied/no-key/no-log — `test(profiles): cover password recovery paths`

## M3 — Password generator
- [x] T25 `core/combination_generator.py` charsets/lengths/estimate — `feat(generator): add charset and length engine`
- [x] T26 Streaming export with progress, cancel and preflight — `feat(generator): stream candidates with progress and cancel`
- [x] T27 `tests/test_generator.py` correctness/cancel/file output — `test(generator): cover generation and cancellation`

## M4 — Dictionary management
- [x] T28 `core/dictionary_manager.py` streaming import/clean/dedupe/export — `feat(dictionary): add streamed dictionary cleaning`
- [x] T29 `tests/test_dictionary.py` encodings/dupes/invalid/export — `test(dictionary): cover cleaning pipeline`

## M5 — Authorization and audit
- [x] T30 `core/authorization.py` attestation token, TTL, attempt budget — `feat(audit): add authorization gate`
- [x] T31 `tests/test_authorization.py` wrong SSID/expiry/replay/budget — `test(audit): cover authorization gate`
- [x] T32 `core/offline_auditor.py` candidate analysis + recommendations — `feat(audit): add offline policy auditor`
- [x] T33 Test proves the offline auditor cannot authenticate — `test(audit): prove offline auditor cannot authenticate`
- [x] T34 Gated single-shot live verification with cleanup and cooldown — `feat(audit): add gated single-candidate verification`
- [x] T35 `tests/test_live_verify.py` fake backend success/fail/timeout/cleanup — `test(audit): cover live verification with fake backend`

## M6 — UI foundation
- [x] T36 `ui/theme.py` palette, fonts, ttk dark styling, DPI — `feat(ui): add theme and typography`
- [x] T37 `ui/widgets.py` Card/StatCard/NavButton/Badge/Toast/ProgressRow — `feat(ui): add shared widgets`
- [x] T38 `ui/app.py` shell, router, status bar, queue pump — `feat(ui): build application shell`
- [x] T39 `main.py` guards, single instance, crash dialog, shutdown — `feat(app): add entrypoint and lifecycle guards`

## M7 — Views
- [x] T40 Dashboard with live stats and quick actions — `feat(ui): implement dashboard`
- [x] T41 Available Networks table, search, sort, auto-refresh, details — `feat(ui): implement network explorer`
- [x] T42 Saved Passwords list, reveal/copy, per-profile errors — `feat(ui): implement saved password recovery`
- [x] T43 Password Generator controls, estimate, export, progress — `feat(ui): implement password generator`
- [x] T44 Dictionary manager UI (import/preview/clean/export) — `feat(ui): implement dictionary manager UI`
- [x] T45 Authorized Audit setup, scope, attestation, modes - `feat(ui): implement audit setup`
- [x] T46 Audit results dialog with masked credential - `feat(ui): implement audit results`
- [x] T47 Activity Logs live table, filter, clear, export - `feat(ui): implement activity log view`
- [x] T48 Settings scan interval, log level, clipboard, reset - `feat(ui): implement settings`
- [x] T49 About version, scope, disclaimers, license - `feat(ui): implement about page`

## M8 — Integration and QA
- [x] T50 Shared `AppState` wiring across dashboard/scanner/profiles — `feat(app): integrate shared state across views`
- [x] T51 Cross-view flows and scan→audit guard — `feat(app): wire cross-view workflows`
- [x] T52 Keyboard shortcuts, empty/error/busy states, min size polish — `polish(ui): refine interaction states`
- [x] T53 `tests/test_smoke_gui.py` navigate all 8 pages — `test(ui): add navigation smoke test`
- [x] T54 Full pytest run green, results recorded — `test: achieve green suite and record results`
- [ ] T55 Manual live pass: scan, recovery, generation, offline audit, log grep — `test(manual): verify against live adapter`

## M9 — Documentation and release
- [x] T56 Complete `README.md` — `docs: write complete README`
- [x] T57 `docs/SECURITY.md`, `docs/TROUBLESHOOTING.md`, `docs/PACKAGING.md` — `docs: add security and operations guides`
- [x] T58 `build.spec`, `run.ps1`, PyInstaller instructions — `build: add PyInstaller packaging`
- [ ] T59 Final ledger/changelog sweep, v1.0.0 tag — `chore(release): v1.0.0`

## Verification log
| Date | Command | Result |
|---|---|---|
| 2026-12-04 | `python -m pytest -q tests/test_config.py` | 10 passed |
| 2026-12-04 | `python -m pytest -q tests/test_logger.py` | 8 passed |
| 2026-12-04 | `python -m pytest -q tests/test_validators.py` | 8 passed |
| 2026-12-04 | `python -m pytest -q tests/test_security.py` | 6 passed |
| 2026-12-04 | `python -m pytest -q tests/test_threading.py` | 6 passed |
| 2026-12-04 | `python -m pytest -q tests/test_models.py` | 5 passed |
| 2026-12-04 | `python -m pytest -q tests/test_backend.py` | 6 passed |
| 2026-12-04 | Native API live probe (real adapter) | 6 interfaces/profile-key reads OK; 9 networks with BSSID/channel/frequency |
| 2026-12-04 | `python -m pytest -q tests/test_netsh_backend.py` | 6 passed |
| 2026-12-04 | `python -m pytest -q tests/test_scanner.py tests/test_network_manager.py` | 16 passed |
| 2026-12-04 | `python -m pytest -q` | 71 passed |
| 2026-12-04 | `python -m pytest -q tests/test_password_recovery.py` | 11 passed |
| 2026-12-04 | `python -m pytest -q tests/test_generator.py` | 17 passed |
| 2026-12-04 | `python -m pytest -q tests/test_dictionary.py` | 9 passed |
| 2026-12-04 | `python -m pytest -q tests/test_authorization.py` | 10 passed |
| 2026-12-04 | `python -m pytest -q tests/test_auditor.py` | 6 passed |
| 2026-12-04 | `python -m pytest -q tests/test_live_verify.py` | 11 passed |
| 2026-12-04 | UI shell smoke (fake backend, all 8 pages) | 8 pages navigate and close cleanly |
| 2026-12-04 | `python main.py --smoke --allow-multiple` | exit 0, no crash log |
| 2026-12-04 | Mutex double-acquire check | first True, second False |
| 2026-12-04 | Dashboard smoke (fake backend) | connection/profile stats render, no errors |
| 2026-12-04 | Networks smoke (fake backend) | 3 rows, filter and detail render, no errors |
| 2026-12-04 | Passwords smoke (fake backend) | 2 profiles, reveal + copy work, no errors |
| 2026-12-04 | Generator smoke (fake backend) | estimate, 200-line preview, 17,576-line export, no errors |
| 2026-12-04 | Dictionary smoke (fake backend) | inspect + clean output correct, no errors |
| 2026-12-04 | Audit smoke (fake backend) | offline 676 scored, live verify + cleanup, wrong-key path, no errors |
| 2026-12-04 | Audit report dialog smoke | masked/reveal/copy, summary excludes credential, closes cleanly |
| 2026-12-04 | Activity Logs smoke | live refresh, search/level/category filters, copy, export, clear, no errors |
| 2026-12-04 | Settings smoke | save/reload config, runtime logger/clipboard/auto-scan sync, reset defaults |
| 2026-12-04 | About smoke | diagnostics copy, license viewer/copy, on-hide close, no errors |
| 2026-12-04 | `python -m pytest -q tests/test_app_state.py` | 4 passed |
| 2026-12-04 | `.\.venv\Scripts\python.exe -m pytest -q` (after T51 + AppState rename fix) | 139 passed, exit 0 |
| 2026-12-04 | `.\.venv\Scripts\python.exe main.py --smoke --allow-multiple` | exit 0 (after AppState name-conflict fix) |
| 2026-12-04 | `.\.venv\Scripts\python.exe -m pytest -q tests/test_smoke_gui.py` | 1 passed |
| 2026-12-04 | T52 polish | Ctrl+F search shortcut + Escape clears search in Networks/Passwords/Logs |
| 2026-12-04 | `.\.venv\Scripts\python.exe -m pytest -q` (full suite) | 140 passed, exit 0 |

## Run commands (Windows / PowerShell)

```powershell
# From project root
cd C:\Users\A.Rehman\Downloads\wifi

# Run with project venv (recommended)
.\.venv\Scripts\python.exe main.py

# Or activate venv then run
.\.venv\Scripts\Activate.ps1
python main.py

# Helper script
.\run.ps1

# Smoke test
.\.venv\Scripts\python.exe main.py --smoke --allow-multiple

# Full tests
.\.venv\Scripts\python.exe -m pytest -q
```
