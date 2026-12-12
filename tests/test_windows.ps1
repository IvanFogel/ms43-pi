# Non-destructive fixture. No Windows Storage cmdlet below reaches a device.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
foreach ($file in 'Install-MS43Pi.ps1', 'Update-MS43Pi.ps1', 'installer/drives.ps1') {
    $tokens = $null
    $errors = $null
    $filePath = Join-Path $root $file
    $null = [System.Management.Automation.Language.Parser]::ParseFile($filePath, [ref]$tokens, [ref]$errors)
    if ($errors.Count -ne 0) { throw "PowerShell parse failed in $file" }
}

function Get-CimInstance {
    param([string]$ClassName)
    if ($ClassName -ne 'Win32_DiskDrive') { throw 'Unexpected inventory request' }
    @(
        [pscustomobject]@{ Index = 1; MediaType = 'Fixed'; Capabilities = @(3, 4); PNPDeviceID = 'internal' }
        [pscustomobject]@{ Index = 2; MediaType = ''; Capabilities = @(3, 7); PNPDeviceID = 'testreader' }
        [pscustomobject]@{ Index = 3; MediaType = 'Removable Media'; Capabilities = @(); PNPDeviceID = 'SD-Card' }
    )
}

function Get-Disk {
    foreach ($number in 1, 2, 3, 4) {
        [pscustomobject]@{
            Number = $number
            FriendlyName = "Test $number"
            BusType = 'USB'
            Size = 2000000000L
            UniqueId = "id$number"
            SerialNumber = "serial$number"
            Signature = 3400 + $number
            IsBoot = ($number -eq 1)
            IsSystem = ($number -eq 1)
            IsOffline = $false
            IsReadOnly = ($number -eq 3)
        }
    }
}

$rows = (& (Join-Path $root 'installer/drives.ps1')) | ConvertFrom-Json
if ($rows.Count -ne 3) { throw 'A drive without matching media metadata was listed' }
if ($rows[0].removable -or !$rows[0].system) { throw 'The system disk was misclassified' }
if (!$rows[1].removable -or $rows[1].number -ne 2 -or $rows[1].size -ne 2000000000L -or
    $rows[1].fingerprint -ne 'id2|testreader|serial2||3402') { throw 'Removable media mismatch' }
if (!$rows[2].removable -or !$rows[2].readonly) { throw 'Write protection was lost' }
Write-Output 'Windows scripts parsed and fixture disk inventory passed'
