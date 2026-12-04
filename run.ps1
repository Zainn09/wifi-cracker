param(
    [switch]$Smoke,
    [switch]$AllowMultiple,
    [string]$Page = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = "python"
}

$argsList = @("main.py")
if ($Smoke) { $argsList += "--smoke" }
if ($AllowMultiple) { $argsList += "--allow-multiple" }
if ($Page) { $argsList += @("--page", $Page) }

& $python @argsList
exit $LASTEXITCODE
