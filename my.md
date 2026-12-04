MASTER DEVELOPMENT PROMPT
WiFi Explorer – Advanced Wi-Fi Discovery & Password Auditing Suite

Act as a senior Python developer, Windows networking engineer, cybersecurity application developer, and professional desktop UI designer.

Your task is to develop a complete, functional Windows 11 desktop application called WiFi Explorer.

This must be a real working Python application, not a visual prototype or a collection of placeholder buttons.

The application is designed for discovering nearby Wi-Fi networks, recovering previously saved Wi-Fi passwords from the user's own Windows computer, and performing authorized Wi-Fi security audits on networks owned by the user or for which the user has explicit permission.

All functionality must be implemented with appropriate security restrictions.

1. PROJECT OVERVIEW

Application name: WiFi Explorer

Target operating system: Windows 11

Programming language: Python 3.11+

GUI framework: CustomTkinter

Application type: Desktop application

Delivery format: Complete Python project with source files.

Primary objectives:

Discover all currently visible nearby Wi-Fi networks.
Display detailed information about discovered networks.
Allow users to select any visible network.
Recover passwords for Wi-Fi profiles saved on the user's computer.
Generate configurable password combinations for offline security auditing.
Import custom password dictionaries.
Perform authorized password verification using explicitly supplied credentials.
Provide real-time progress, activity logs, and results.
Maintain a professional and user-friendly interface.

Do not fabricate network information or display simulated results as real results.

2. TECHNOLOGY STACK

Use the following technologies:

Python 3.11 or newer.
CustomTkinter for the graphical interface.
Windows WLAN API or supported Windows networking commands.
Subprocess for executing Windows networking commands.
Threading for background operations.
JSON for application configuration.
Logging for activity records.
PyInstaller compatibility for optional executable packaging.

Keep the code modular and maintainable.

3. GRAPHICAL USER INTERFACE

Create a modern, premium-looking dark interface.

Design inspiration:

Professional cybersecurity dashboards.
Modern Windows desktop applications.
Dark navy backgrounds.
Blue and cyan accent colors.
Rounded panels.
Modern typography.
Clear visual hierarchy.
Subtle hover effects.
Professional icons.

Main window requirements:

Application title: WiFi Explorer.
Resizable window.
Minimum recommended resolution: 1100 x 700.
Navigation sidebar.
Main content area.
Status bar.
Network adapter status.
Live activity indicator.

Create the following navigation sections:

Dashboard
Available Networks
Saved Wi-Fi Passwords
Password Generator
Authorized Security Audit
Activity Logs
Settings
About
4. DASHBOARD

Create a dashboard containing:

Total networks discovered.
Currently connected Wi-Fi network.
Wi-Fi adapter status.
Current signal strength.
Number of saved Wi-Fi profiles.
Last scan time.
Recent activity.

Include quick-action buttons:

Scan Networks.
View Saved Passwords.
Open Password Generator.
Start Authorized Audit.

Dashboard statistics must use actual application data.

5. WI-FI NETWORK SCANNER

Implement real Wi-Fi network discovery using Windows networking functionality.

The scanner must discover all networks currently visible to the computer's wireless adapter.

Display these fields:

SSID / Network Name.
BSSID / Access Point MAC Address.
Signal strength percentage.
Security protocol.
Authentication type, when available.
Encryption type, when available.
Channel, when available.
Network frequency, when available.
Whether the network is currently connected.

Features:

Scan Networks button.
Refresh button.
Automatic periodic refresh.
Search and filter.
Sort by signal strength.
Sort alphabetically.
Select a network.
Display network details.
Show network security information.

Important:

Discovering a network must not imply authorization to access it.

Display every visible network regardless of ownership, but restrict security auditing to networks for which authorization has been confirmed.

Handle hidden SSIDs and unavailable network fields gracefully.

6. SAVED WI-FI PASSWORD RECOVERY

Implement a dedicated password recovery section.

Its purpose is to retrieve Wi-Fi credentials legitimately saved in the current Windows user's computer.

Requirements:

Enumerate saved Windows Wi-Fi profiles.
Display profile names.
Display the associated security information when available.
Allow selection of a saved profile.
Retrieve its saved password using supported Windows functionality and appropriate permissions.
Mask passwords by default.
Add a Show/Hide Password button.
Add Copy Password functionality.
Display clear error messages if a password is unavailable.
Never save recovered passwords to application logs.

Require appropriate Windows permissions where necessary.

Do not attempt to retrieve credentials from other computers, devices, or unrelated accounts.

7. CONFIGURABLE PASSWORD GENERATOR

Create a dedicated Password Generator module for offline security auditing.

The user must be able to configure character sets and password lengths.

Character set options:

A. Numbers: 0123456789

B. Lowercase letters: abcdefghijklmnopqrstuvwxyz

C. Uppercase letters: ABCDEFGHIJKLMNOPQRSTUVWXYZ

D. Special characters: !@#$%^&*()_+-=[]{};:,.?

E. Custom character set: Allow users to enter their own characters.

Allow multiple character sets to be enabled simultaneously.

Password length settings:

Minimum length.
Maximum length.
Custom fixed length.

Additional controls:

Remove duplicate characters.
Include selected character categories.
Exclude selected characters.
Import custom candidate lists.
Export generated candidates to a local file.
Estimate the size of the search space.
Estimate storage requirements before generating large files.
Cancel generation.
Display generation progress.

The generator must support offline generation and analysis only.

Do not connect it to arbitrary nearby wireless networks or automatically submit generated candidates to live routers.

Avoid freezing the GUI when generating large candidate sets.

8. PASSWORD DICTIONARY MANAGEMENT

Create a password dictionary management interface.

Allow users to:

Import TXT files.
Preview imported entries.
Count total candidates.
Remove duplicate entries.
Validate password formats.
Remove empty lines.
Export cleaned lists.
Cancel processing.

Show file size and estimated processing time where practical.

Do not upload password dictionaries to external services.

9. AUTHORIZED WI-FI SECURITY AUDIT

Create a dedicated Authorized Security Audit section.

The application must support networks owned by the user or networks for which explicit testing permission has been granted.

Before starting an audit:

Require an authorization confirmation.
Display the selected SSID.
Display the network security type.
Explain the permitted testing scope.

Supported functions:

Validate user-supplied password candidates offline.
Import a user-provided candidate dictionary.
Analyze password length and complexity.
Assess password-policy weaknesses.
Verify explicitly supplied credentials through supported authorized network authentication checks.
Display clear success and failure statuses.

Do not implement:

Unrestricted live brute-force attacks.
Automated exhaustive password submissions against arbitrary routers.
Authentication bypass.
Exploitation of Wi-Fi vulnerabilities.
Credential interception.
Unauthorized access to third-party networks.

The auditing module must respect the distinction between offline candidate generation and actual network authentication.

10. AUDIT RESULTS WINDOW

Create a professional results interface.

Display:

Selected network.
Audit type.
Authorization status.
Start time.
End time.
Number of candidates analyzed.
Number of valid candidate formats.
Result status.
Error messages.
Security recommendations.

If a credential has been legitimately verified, display the result with a masked password by default.

Add a button to reveal or copy the verified credential.

Never claim a password has been discovered unless it has actually been verified.

11. LIVE PROGRESS AND ACTIVITY LOGS

Create a live activity panel.

Show messages such as:

Wi-Fi adapter detected.
Network scan started.
Scan completed.
Networks discovered.
Saved profiles loaded.
Password dictionary imported.
Offline audit started.
Audit completed.
Operation cancelled.
Permission error.
Network unavailable.

Include:

Timestamp.
Operation type.
Status.
Error details when applicable.

Never write actual passwords into logs.

Provide buttons to:

Clear logs.
Export logs.
Filter by operation type.
12. PERFORMANCE REQUIREMENTS

The application must remain responsive.

Requirements:

Use background threads for network scanning and long-running operations.
Do not run blocking commands on the GUI thread.
Communicate results to the interface safely.
Provide cancellation support.
Prevent duplicate operations.
Release resources after completion.
Handle unexpected exceptions.
Avoid excessive Wi-Fi scanning.
Ensure background operations stop cleanly when the application closes.
13. SECURITY AND PRIVACY

Implement the following security principles:

Keep all operations local.
Do not transmit credentials to external servers.
Do not store passwords in plaintext logs.
Mask sensitive credentials by default.
Do not collect unnecessary personal information.
Require authorization before network auditing.
Validate all imported files.
Avoid unsafe command construction.
Use subprocess argument lists rather than shell command concatenation.
Handle permissions securely.
14. PROJECT FILE STRUCTURE

Organize the complete project as follows:

WiFiExplorer/ │ ├── main.py ├── config.py ├── requirements.txt ├── README.md ├── LICENSE │ ├── ui/ │ ├── init.py │ ├── dashboard.py │ ├── network_view.py │ ├── password_view.py │ ├── generator_view.py │ ├── audit_view.py │ ├── logs_view.py │ ├── settings_view.py │ └── about_view.py │ ├── core/ │ ├── init.py │ ├── wifi_scanner.py │ ├── saved_profiles.py │ ├── password_recovery.py │ ├── combination_generator.py │ ├── dictionary_manager.py │ ├── offline_auditor.py │ ├── network_manager.py │ └── authorization.py │ ├── utils/ │ ├── init.py │ ├── logger.py │ ├── validators.py │ ├── security.py │ ├── threading_utils.py │ └── windows_permissions.py │ ├── assets/ │ ├── icons/ │ └── images/ │ ├── data/ │ └── config.json │ ├── logs/ │ └── tests/ ├── test_scanner.py ├── test_generator.py ├── test_validators.py └── test_dictionary.py

15. DEPENDENCIES

Create requirements.txt containing all required dependencies.

Prefer lightweight, actively maintained libraries.

Provide exact installation commands.

Do not add unnecessary libraries.

16. TESTING

Test the following:

Application startup.
GUI navigation.
Wi-Fi scanning.
Network information display.
Saved profile enumeration.
Saved password retrieval with proper permissions.
Password generation.
Character set configuration.
Password length validation.
Dictionary imports.
Duplicate removal.
Offline audit.
Authorization confirmation.
Activity logging.
Cancellation.
Error handling.

Use mocked network responses for automated unit tests.

Never represent mocked results as actual network discovery.

17. README AND INSTALLATION

Create a detailed README.md.

Include:

Project overview.
Windows 11 requirements.
Python installation.
Dependency installation.
Project setup.
How to launch the application.
How to scan Wi-Fi networks.
How to retrieve saved passwords.
How to configure the password generator.
How to import password dictionaries.
How to perform authorized audits.
Troubleshooting.
Security limitations.

The primary launch command must be:

python main.py

18. OPTIONAL EXECUTABLE PACKAGING

Prepare the project for future PyInstaller packaging.

Provide instructions for creating a Windows executable.

Example command:

pyinstaller --noconfirm --windowed --name WiFiExplorer main.py

The Python project must remain fully usable without packaging it into an executable.

19. DEVELOPMENT AND DELIVERY INSTRUCTIONS

This is a complete software development task.

Do not simply provide architectural suggestions.

Actually create all project files and implement the functionality.

Follow these stages:

Stage 1: Create the project structure and dependencies.

Stage 2: Implement actual Wi-Fi scanning.

Stage 3: Implement saved-profile enumeration and password recovery.

Stage 4: Implement the configurable offline password generator.

Stage 5: Implement dictionary management.

Stage 6: Implement authorized security auditing.

Stage 7: Build the graphical interface.

Stage 8: Integrate all modules.

Stage 9: Run tests and fix errors.

Stage 10: Write complete installation and usage documentation.

IMPORTANT DELIVERY RULES:

Do not omit files.
Do not use placeholder functions.
Do not leave nonfunctional buttons.
Do not invent scan results.
Do not claim tests passed without actually running them.
Do not hide errors.
Keep modules separate.
Include comments for important functionality.
Ensure imports work from the project root.
Make the application runnable using python main.py.

If the full project is too large to generate in one response, create it in clearly numbered stages, preserving the same architecture and ensuring every file is eventually delivered.

The final result must be a polished, functional, maintainable Windows 11 Python desktop application called WiFi Explorer.