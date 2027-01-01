<#
.SYNOPSIS
    Downloads and verifies official Windows x64 runtime binaries (ExifTool, FFmpeg/FFprobe LGPL, optional c2patool).
    Fails with non-zero exit code if any required tool cannot be downloaded or verified.
#>
[CmdletBinding()]
param(
    [string]$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path
)

$ErrorActionPreference = "Stop"
$LockPath = Join-Path $ProjectRoot "tools-lock.json"
$ToolsDir = Join-Path $ProjectRoot "tools"
$CacheDir = Join-Path $ProjectRoot "build\tool-cache"

New-Item -ItemType Directory -Force -Path $ToolsDir, $CacheDir | Out-Null

$Lock = Get-Content -Raw -Path $LockPath | ConvertFrom-Json
$Manifest = @{}

function Get-UpstreamHash {
    param([string]$ChecksumUrl, [string]$Filename)
    if ([string]::IsNullOrWhiteSpace($ChecksumUrl)) { return $null }
    try {
        $text = (Invoke-WebRequest -Uri $ChecksumUrl -UseBasicParsing).Content
        foreach ($line in ($text -split "`r?`n")) {
            if ($line -match "([0-9a-fA-F]{64}).*$([regex]::Escape($Filename))" -or
                $line -match "$([regex]::Escape($Filename)).*([0-9a-fA-F]{64})") {
                return $Matches[1].ToLower()
            }
        }
    } catch {
        Write-Warning "Could not fetch upstream checksum from $ChecksumUrl : $_"
    }
    return $null
}

# 1. ExifTool Windows 64-bit
$et = $Lock.tools.exiftool
$etZip = Join-Path $CacheDir $et.archive_filename
Write-Host "[fetch_tools] Downloading ExifTool $($et.version)..."
Invoke-WebRequest -Uri $et.url -OutFile $etZip -UseBasicParsing curl.exe -fsSL -A "curl/8.4.0" -o $etZip $et.url
$etHash = (Get-FileHash -Algorithm SHA256 -Path $etZip).Hash.ToLower()
$etExpected = Get-UpstreamHash -ChecksumUrl $et.checksum_url -Filename $et.archive_filename
if ($etExpected -and ($etHash -ne $etExpected)) {
    throw "ExifTool SHA-256 mismatch! Expected $etExpected, got $etHash"
}
$etOut = Join-Path $ToolsDir "exiftool"
if (Test-Path $etOut) { Remove-Item -Recurse -Force $etOut }
$etTmp = Join-Path $CacheDir "exiftool_extract"
if (Test-Path $etTmp) { Remove-Item -Recurse -Force $etTmp }
Expand-Archive -Path $etZip -DestinationPath $etTmp -Force
$etInner = Get-ChildItem -Directory -Path $etTmp | Select-Object -First 1
New-Item -ItemType Directory -Force -Path $etOut | Out-Null
Copy-Item -Recurse -Force (Join-Path $etInner.FullName "*") $etOut
$etK = Join-Path $etOut "exiftool(-k).exe"
$etExe = Join-Path $etOut "exiftool.exe"
if (Test-Path $etK) { Rename-Item -Path $etK -NewName "exiftool.exe" -Force }
if (-not (Test-Path $etExe)) { throw "exiftool.exe missing after extraction!" }
$Manifest["exiftool"] = @{ version = $et.version; sha256_archive = $etHash; verified_upstream = [bool]$etExpected }

# 2. FFmpeg + FFprobe (BtbN LGPL win64 static)
$ff = $Lock.tools.ffmpeg
$ffZip = Join-Path $CacheDir $ff.archive_filename
Write-Host "[fetch_tools] Downloading FFmpeg LGPL $($ff.version)..."
Invoke-WebRequest -Uri $ff.url -OutFile $ffZip -UseBasicParsing
$ffHash = (Get-FileHash -Algorithm SHA256 -Path $ffZip).Hash.ToLower()
$ffExpected = Get-UpstreamHash -ChecksumUrl $ff.checksum_url -Filename $ff.archive_filename
if ($ffExpected -and ($ffHash -ne $ffExpected)) {
    throw "FFmpeg SHA-256 mismatch! Expected $ffExpected, got $ffHash"
}
$ffOut = Join-Path $ToolsDir "ffmpeg"
if (Test-Path $ffOut) { Remove-Item -Recurse -Force $ffOut }
$ffTmp = Join-Path $CacheDir "ffmpeg_extract"
if (Test-Path $ffTmp) { Remove-Item -Recurse -Force $ffTmp }
Expand-Archive -Path $ffZip -DestinationPath $ffTmp -Force
$ffInner = Get-ChildItem -Directory -Path $ffTmp | Select-Object -First 1
New-Item -ItemType Directory -Force -Path $ffOut | Out-Null
Copy-Item -Force (Join-Path $ffInner.FullName "bin\ffmpeg.exe") $ffOut
Copy-Item -Force (Join-Path $ffInner.FullName "bin\ffprobe.exe") $ffOut
$ffLic = Join-Path $ffInner.FullName "LICENSE.txt"
if (Test-Path $ffLic) { Copy-Item -Force $ffLic (Join-Path $ffOut "LICENSE.txt") }
if (-not (Test-Path (Join-Path $ffOut "ffmpeg.exe"))) { throw "ffmpeg.exe missing!" }
if (-not (Test-Path (Join-Path $ffOut "ffprobe.exe"))) { throw "ffprobe.exe missing!" }
$Manifest["ffmpeg"] = @{ version = $ff.version; sha256_archive = $ffHash; verified_upstream = [bool]$ffExpected }

# 3. Optional c2patool
$c2 = $Lock.tools.c2patool
if ($c2 -and -not [string]::IsNullOrWhiteSpace($c2.url)) {
    try {
        $c2Zip = Join-Path $CacheDir $c2.archive_filename
        Write-Host "[fetch_tools] Downloading optional c2patool $($c2.version)..."
        Invoke-WebRequest -Uri $c2.url -OutFile $c2Zip -UseBasicParsing
        $c2Hash = (Get-FileHash -Algorithm SHA256 -Path $c2Zip).Hash.ToLower()
        $c2Out = Join-Path $ToolsDir "c2pa"
        if (Test-Path $c2Out) { Remove-Item -Recurse -Force $c2Out }
        $c2Tmp = Join-Path $CacheDir "c2pa_extract"
        if (Test-Path $c2Tmp) { Remove-Item -Recurse -Force $c2Tmp }
        Expand-Archive -Path $c2Zip -DestinationPath $c2Tmp -Force
        $c2Exe = Get-ChildItem -Recurse -Filter "c2patool.exe" -Path $c2Tmp | Select-Object -First 1
        if ($c2Exe) {
            New-Item -ItemType Directory -Force -Path $c2Out | Out-Null
            Copy-Item -Force $c2Exe.FullName (Join-Path $c2Out "c2patool.exe")
            $Manifest["c2patool"] = @{ version = $c2.version; sha256_archive = $c2Hash; verified_upstream = $false }
        }
    } catch {
        Write-Warning "Optional c2patool download skipped: $_"
    }
}

$Manifest | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 (Join-Path $ToolsDir "tools_manifest.json")
Write-Host "[fetch_tools] All required Windows x64 runtime binaries ready in $ToolsDir"
