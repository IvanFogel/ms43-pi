$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$devices = Get-CimInstance -ClassName Win32_DiskDrive
$result = @(foreach ($disk in Get-Disk) {
    $physical = @($devices | Where-Object { $_.Index -eq $disk.Number })
    if ($physical.Count -ne 1) { continue }
    $media = $physical[0]
    $removable = (($media.Capabilities -contains 7) -or ($media.MediaType -match 'removable'))
    [pscustomobject]@{
        number = $disk.Number
        name = $disk.FriendlyName
        bus = [string]$disk.BusType
        size = $disk.Size
        fingerprint = "$($disk.UniqueId)|$($media.PNPDeviceID)|$($disk.SerialNumber)|$($disk.Guid)|$($disk.Signature)"
        boot = $disk.IsBoot
        system = $disk.IsSystem
        offline = $disk.IsOffline
        readonly = $disk.IsReadOnly
        removable = $removable
    }
})
ConvertTo-Json -InputObject $result -Compress
