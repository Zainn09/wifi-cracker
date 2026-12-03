# Architecture

WiFi Explorer is a layered Windows desktop app: a thin CustomTkinter UI on top of
testable services that talk to the OS through a single backend interface.

```
main.py ──► ui/app.py ──► ui/<views>.py
                │              │
                └──► core services ◄── AppState (single source of truth)
                          │
                    core/backend.py (Protocol)
                    ├── core/wlan_api.py    native WLAN API (ctypes)
                    └── core/netsh_backend.py  fallback
```

## Layers

### 1. UI (`ui/`)
- `app.py` owns the window, sidebar router, top bar, status bar and a 100 ms queue pump.
- Views never block: they call `AppSubmit`-style methods, receive progress events and render state.
- `theme.py` centralises palette/fonts; `widgets.py` holds reusable cards, badges, toasts, progress rows.
- Tables use `ttk.Treeview` (fast with hundreds of rows) styled dark.

### 2. Services (`core/`)
- `wifi_scanner.py` merges SSID-level scan results with BSSID entries, dedupes, marks the
  connected network, sorts, and enforces a 15 s scan floor.
- `saved_profiles.py` / `password_recovery.py` enumerate this user's Windows profiles and fetch a
  key only on demand; nothing is cached and secrets are never logged.
- `combination_generator.py` produces candidates lazily (`itertools.product`) and streams exports.
- `dictionary_manager.py` cleans/dedupes files in a streaming pass.
- `offline_auditor.py` has no backend reference by design, so it physically cannot connect.
- `authorization.py` issues short-lived, single-use, SSID-bound tokens for live checks.
- `live_verifier.py` performs exactly one gated connect attempt with a temporary profile and always
  cleans it up.
- `network_manager.py` selects the backend and exposes adapter/connection status.

### 3. Platform backend (`core/backend.py` + implementations)
`WlanBackend` is a Protocol: interfaces, scan, current connection, profile list/XML/key,
set/delete profile, connect, disconnect. `FakeWlanBackend` implements it for tests and the GUI smoke
test. `WlanApiBackend` uses `ctypes` against `wlanapi.dll`; `NetshBackend` shells out with argument
lists only (never `shell=True`).

### 4. Utilities (`utils/`)
- `logger.py`: bounded in-memory ring buffer, listener callbacks, rotating file handler and a
  redaction filter applied to every record.
- `threading_utils.py`: `TaskRunner` enforces one worker per action key, emits typed events through a
  queue and supports cooperative cancellation plus shutdown joins.
- `security.py`: masking, `Secret` wrapper, clipboard copy with scheduled clearing.
- `validators.py`: SSID/key/length/file/BSSID validation.
- `config_store.py`: atomic JSON persistence.
- `paths.py`: repo vs `%LOCALAPPDATA%` for frozen builds.

## Concurrency model

1. A view calls `App.start_task(key, fn)`.
2. `TaskRunner` refuses duplicates, starts a daemon thread, emits `started`.
3. `fn(ctx)` calls `ctx.progress(...)` and `ctx.check_cancelled()` in loops.
4. The UI pump drains the queue and dispatches to the originating view.
5. On close, `App` cancels all tasks, joins with a timeout, closes the backend, then destroys the window.

## Data model

`WifiNetwork` is one logical row (SSID + BSSID). `SavedProfile` mirrors a Windows profile.
`AuditReport` captures counts, timings, authorization state and recommendations.
`AppState` holds the latest scan, adapter status, profiles and audit summary for all views.

## Why these choices

- **Native WLAN API first:** structured, locale-independent, no console flashes; `netsh` fallback
  keeps odd drivers usable.
- **Backend Protocol:** the entire core is testable without a Wi-Fi adapter.
- **Streaming everywhere:** candidate/dictionary operations never materialise huge lists in memory.
- **One authorization object:** live testing constraints cannot be bypassed by another view.
