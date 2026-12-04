# WiFi Explorer

WiFi Explorer is a Windows 10/11 desktop app (Python + CustomTkinter) for inspecting nearby Wi-Fi networks, recovering saved Wi-Fi profiles/passwords on the local machine, generating password candidates, cleaning dictionaries, and running **authorized** offline/live security checks.

> **Authorized use only.** Use this tool only on networks and profiles you own or have explicit permission to test.

## Features

- **Dashboard**: adapter/connection status, last scan summary, saved-profile count, recent activity.
- **Available Networks**: scan nearby networks (SSID, BSSID, signal, security, band/channel), search/filter, rescan.
- **Saved Passwords**: list saved Windows Wi-Fi profiles, reveal/copy recovered keys with safety controls.
- **Password Generator**: configure charset/length rules, estimate counts, preview, export candidates.
- **Dictionary Manager**: inspect/clean/import/export wordlists (trim, dedupe, length filters).
- **Authorized Security Audit**: offline candidate analysis and gated single-candidate live verification (tokenized, budgeted, cleanup).
- **Activity Logs**: live log table with filter/copy/export/clear.
- **Settings / About**: runtime preferences, diagnostics, license/disclaimers.

## Requirements

- Windows 10/11 (uses Windows WLAN APIs / `netsh` fallback)
- Python 3.10+ (3.11/3.13 recommended)
- Dependencies from `requirements.txt` (`customtkinter==5.2.2`)

## Run (development)

From the project folder in PowerShell:

```powershell
# 1) Create/activate venv (if needed)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# If activation is blocked:
# Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

# 2) Install dependencies
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 3) Run
python main.py
```

If `.venv` already exists, you can run directly without activating:

```powershell
.\.venv\Scripts\python.exe main.py
```

Or use the helper script:

```powershell
.\run.ps1
```

### CLI options

```powershell
python main.py --help
python main.py --page networks
python main.py --smoke --allow-multiple
```

## How to use

### 1) Scan nearby Wi-Fi networks
1. Open **Available Networks** (sidebar or `Ctrl+2`).
2. Click **Rescan** (or press `F5`).
3. Use search to filter by SSID/BSSID/security.
4. Select a network to see details.
5. For a network you own/are authorized to test, click **Audit network** to open the audit view with that target preselected.

### 2) Show/recover a saved Wi-Fi password (example: `Spectreco`)
This works only if the Wi-Fi profile is **saved on this Windows PC**.

1. Open **Saved Passwords** (`Ctrl+3`).
2. Click **Refresh**.
3. In search, type `Spectreco`.
4. Select the `Spectreco` profile.
5. Click **Reveal** to show the password (masked by default), or **Copy** to copy it safely.

If `Spectreco` does not appear in Saved Passwords, it is not saved on this PC (being visible in "Available Networks" is not the same as having a saved password). In that case, Windows cannot recover a stored key for it.

### 3) Make/generate combinations for one Wi-Fi (authorized)
Use this for a network you own or have explicit permission to test.

**Option A — Generate candidates (Password Generator)**
1. Open **Password Generator** (`Ctrl+4`).
2. Set charset/length rules (or choose a preset).
3. Click **Preview** to see sample candidates.
4. Click **Export** to save candidates to a file (for your own audit workflow).
5. Click **Use in Audit** to send the current generator settings to the Audit page.

**Option B — Use a dictionary/wordlist**
1. In **Password Generator**, switch to the **Dictionary** tab.
2. Choose a dictionary file.
3. Click **Inspect** / **Clean & export** (optional).
4. Click **Use in Audit**.

**Option C — Run the authorized audit for one target (e.g., Spectreco)**
1. Open **Available Networks**, find `Spectreco`, select it, and click **Audit network**.
   - Or open **Authorized Audit** (`Ctrl+5`) and pick the target manually.
2. Confirm the target SSID/BSSID.
3. Complete the required attestation/authorization checks (own/admin permission).
4. Choose source:
   - **Generator** (combination rules), or
   - **Dictionary** (wordlist file)
5. Run **Offline Audit** (local scoring/analysis, no network auth attempts).
6. Live verification (if enabled/available) is gated: one candidate, tokenized, budgeted, and cleaned up.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

## Project layout

- `main.py` - entrypoint (Windows guard, single-instance mutex, crash logging)
- `ui/` - CustomTkinter UI (app shell, views, widgets, theme)
- `core/` - services (scan, profiles, recovery, generator, dictionary, audit, backend)
- `utils/` - config/logging/security/threading/path helpers
- `tests/` - pytest suite (services + GUI smoke)
- `docs/` - architecture/security/troubleshooting/packaging notes

## Safety and scope

- No packet capture, deauth, brute-force flooding, or password cracking against third-party networks.
- Live verification is gated (authorization attestation, token TTL, attempt budget, cooldown) and cleans up temporary profiles.
- Secrets are masked in UI by default and redacted from logs.

See:
- `docs/SECURITY.md`
- `docs/TROUBLESHOOTING.md`
- `docs/PACKAGING.md`

## License

MIT (`LICENSE`).