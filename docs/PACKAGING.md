# Packaging (PyInstaller / Windows)

## Prerequisites

- Windows 10/11
- Python 3.10+ (venv recommended)
- Project dependencies installed
- PyInstaller installed in the same venv

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install pyinstaller
```

## Build (onedir)

From the project root:

```powershell
.\.venv\Scripts\Activate.ps1
pyinstaller --noconfirm --clean build.spec
```

Output:
- `dist/WiFiExplorer/WiFiExplorer.exe`

## Run the packaged app

```powershell
.\dist\WiFiExplorer\WiFiExplorer.exe
```

## Notes

- The spec collects `customtkinter` data files/submodules (required for CTk themes/assets).
- Build on Windows for Windows targets.
- If antivirus/EDR flags the binary, sign it and verify the build environment.
- Test the packaged build on a clean Windows VM before release.
- Do not bundle secrets or real Wi-Fi keys/logs.

## Dev run commands

```powershell
# run app (venv)
.\.venv\Scripts\python.exe main.py

# or helper
.\run.ps1

# smoke
.\.venv\Scripts\python.exe main.py --smoke --allow-multiple

# tests
.\.venv\Scripts\python.exe -m pytest -q
```