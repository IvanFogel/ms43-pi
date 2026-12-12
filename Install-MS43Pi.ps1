# Run from a PowerShell console. Requires Python 3.11+ and Raspberry Pi Imager.
$ErrorActionPreference = 'Stop'
$entry = Join-Path $PSScriptRoot 'installer/install.py'
if (Get-Command py.exe -ErrorAction SilentlyContinue) {
    & py.exe -3 -I -B $entry @args
} elseif (Get-Command python.exe -ErrorAction SilentlyContinue) {
    & python.exe -I -B $entry @args
} else {
    throw 'Install Python 3.11 or later for Windows and reopen PowerShell.'
}
exit $LASTEXITCODE
