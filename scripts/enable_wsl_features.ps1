param(
    [Parameter(Mandatory = $true)]
    [string]$LogPath
)

$ErrorActionPreference = "Stop"
$lines = [System.Collections.Generic.List[string]]::new()

try {
    foreach ($featureName in @(
        "Microsoft-Windows-Subsystem-Linux",
        "VirtualMachinePlatform"
    )) {
        $result = Enable-WindowsOptionalFeature `
            -Online `
            -FeatureName $featureName `
            -All `
            -NoRestart
        $lines.Add(
            "{0}: {1}; RestartNeeded={2}" -f (
                $featureName,
                $result.State,
                $result.RestartNeeded
            )
        )
    }
    $lines | Set-Content -LiteralPath $LogPath -Encoding utf8
    exit 0
}
catch {
    $lines.Add(($_ | Out-String))
    $lines | Set-Content -LiteralPath $LogPath -Encoding utf8
    exit 1
}
