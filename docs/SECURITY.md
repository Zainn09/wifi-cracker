# Security & Scope

## Authorized use

WiFi Explorer is intended for **local, authorized** Wi-Fi administration and security review:

- Networks you own
- Networks you explicitly administer
- Lab/test environments where you have permission

Do **not** use this tool to access or test networks without permission.

## What this app does

- Enumerates Wi-Fi adapters and scans visible networks using Windows WLAN APIs (with fallback support).
- Reads saved Wi-Fi profiles on the local Windows machine and can recover stored keys where the OS allows it.
- Generates candidate passwords and cleans dictionaries for offline analysis.
- Runs offline audit scoring locally (no network authentication attempts).
- Supports a **gated** live verification path for a single candidate at a time (authorized, tokenized, budgeted, cooldown, cleanup).

## What this app does not do

- No packet capture/monitor mode
- No deauthentication/disassociation attacks
- No handshake capture/cracking workflows
- No online brute-force / password spraying against third-party networks
- No stealth/persistence features

## Guardrails in code

- **Authorization gate** (core/authorization.py): explicit attestation, SSID confirmation, token TTL, one-time token use, attempt budget, cooldown.
- **Live verifier safety** (core/live_verifier.py): one candidate per run, temporary profile cleanup in inally, no raw secrets in logs/UI by default.
- **Secret handling** (utils/security.py, utils/logger.py): masking in UI, redaction in logs, clipboard auto-clear.
- **Threading safety** (utils/threading_utils.py): background tasks/cancellation to keep UI responsive.

## Data handling

- Config is stored locally (JSON) in the app config directory.
- Logs are stored locally and redacted; secrets should not be written to logs.
- Recovered keys are shown masked by default and only revealed on explicit user action.

## Responsible disclosure / reporting

If you find a security issue in this project, document reproduction steps and impacted files and report it privately to the maintainer/owner of the repository.
