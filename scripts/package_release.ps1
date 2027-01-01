<#
.SYNOPSIS
    Packages dist/MetadataCleaner into release/MetadataCleaner_Portable_Windows_x64.zip
    and generates SHA256SUMS.txt.
#>
[CmdletBinding()]
param(
    [string]$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path
)

$ErrorActionPreference = "Stop"
$DistApp = Join-Path $ProjectRoot "dist\MetadataCleaner"
$ReleaseDir = Join-Path $ProjectRoot "release"
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null

$PortableZip = Join-Path $ReleaseDir "MetadataCleaner_Portable_Windows_x64.zip"
if (Test-Path $PortableZip) { Remove-Item -Force $PortableZip }

Write-Host "[package] Creating $PortableZip ..."
Compress-Archive -Path $DistApp -DestinationPath $PortableZip -CompressionLevel Optimal

$Hash = (Get-FileHash -Algorithm SHA256 -Path $PortableZip).Hash.ToLower()
"$Hash  MetadataCleaner_Portable_Windows_x64.zip" | Set-Content -Encoding UTF8 (Join-Path $ReleaseDir "SHA256SUMS.txt")
Write-Host "[package] SHA256: $Hash"
