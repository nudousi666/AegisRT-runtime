param(
    [Parameter(Mandatory = $true)]
    [string]$VmDirectory,

    [string]$DisplayName = "openEuler-24.03-LTS"
)

$ErrorActionPreference = "Stop"
$directory = (Resolve-Path -LiteralPath $VmDirectory).Path
$diskPath = Join-Path $directory "$DisplayName.vmdk"
$vmxPath = Join-Path $directory "$DisplayName.vmx"

if (-not (Test-Path -LiteralPath $diskPath)) {
    throw "openEuler VMDK not found: $diskPath"
}

$vmx = @(
    '.encoding = "UTF-8"',
    'config.version = "8"',
    'virtualHW.version = "17"',
    "displayName = `"$DisplayName`"",
    'guestOS = "other5xlinux-64"',
    'memsize = "4096"',
    'numvcpus = "2"',
    'cpuid.coresPerSocket = "2"',
    'firmware = "bios"',
    'tools.syncTime = "TRUE"',
    'scsi0.present = "TRUE"',
    'scsi0.virtualDev = "lsilogic"',
    'scsi0:0.present = "TRUE"',
    "scsi0:0.fileName = `"$DisplayName.vmdk`"",
    'scsi0:0.deviceType = "disk"',
    'ethernet0.present = "TRUE"',
    'ethernet0.virtualDev = "e1000"',
    'ethernet0.connectionType = "nat"',
    'ethernet0.addressType = "generated"',
    'ethernet0.startConnected = "TRUE"',
    'floppy0.present = "FALSE"',
    'ide1:0.present = "FALSE"',
    'vmci0.present = "TRUE"',
    'msg.autoAnswer = "TRUE"'
)

[System.IO.File]::WriteAllLines(
    $vmxPath,
    $vmx,
    [System.Text.UTF8Encoding]::new($false)
)

Write-Output $vmxPath
