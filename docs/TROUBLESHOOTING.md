# Troubleshooting

## App does not start

### ModuleNotFoundError: No module named 'customtkinter'
You are likely running with system Python instead of the project virtual environment.

Use:

`powershell
.\.venv\Scripts\python.exe main.py
`

Or activate .venv and install dependencies:

`powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
`

### WiFi Explorer uses the Windows WLAN API and runs only on Windows 10/11.
This app is Windows-only. Run it on Windows 10/11.

### App says it is already running
A single-instance mutex prevents duplicate sessions. Close the existing window or run:

`powershell
.\.venv\Scripts\python.exe main.py --allow-multiple
`

## Scan shows no networks / adapter unavailable

- Ensure Wi-Fi is enabled (airplane mode off).
- Confirm a Wi-Fi adapter is present and drivers are installed.
- Try **Refresh** / **Rescan** on the Networks page.
- Some systems expose adapters but block scans; check Activity Logs for backend errors.

## Saved passwords are missing or access denied

- Windows may restrict key material for some profiles.
- Run the app as a user with permission to read the profile.
- Some profiles have no recoverable key (open networks / enterprise configs / unavailable key material).

## UI appears frozen

- Long operations run in background tasks; check the status/progress indicator.
- If a task is stuck, use the view cancel action (where available) and check logs/.
- Collect logs/app.log and logs/crash.log (if present) for diagnosis.

## Tests / smoke checks

`powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe main.py --smoke --allow-multiple
`

## Logs and config locations

The app stores runtime files under the project/user app data location used by utils.paths (see Settings/About for diagnostics). Local project folders also include:
- logs/ (runtime logs/crash logs)
- data/ (config/data files)
