<#
.SYNOPSIS
    End-to-end Windows x64 Portable Builder:
    1. Creates clean Python venv & installs pinned build/runtime dependencies
    2. Fetches & verifies bundled Windows binaries (ExifTool, FFmpeg/FFprobe LGPL, optional c2patool)
    3. Runs full pytest suite
    4. Builds frozen PyInstaller --onedir bundle (MetadataCleaner.exe)
    5. Assembles portable layout (tools/, licenses/, README.txt, FORMAT_SUPPORT.md, BUILD_INFO.json)
    6. Packages ZIP + SHA256SUMS.txt
    7. Runs isolated frozen smoke test
#>
[CmdletBinding()]
param(
    [string]$PythonExe = "python",
    [switch]$SkipToolFetch
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path
Set-Location $ProjectRoot

Write-Host "[build] Project root: $ProjectRoot"
$VenvDir = Join-Path $ProjectRoot ".venv-build"
if (Test-Path $VenvDir) { Remove-Item -Recurse -Force $VenvDir }

Write-Host "[build] Creating clean build venv..."
& $PythonExe -m venv $VenvDir
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"
$VenvPip = Join-Path $VenvDir "Scripts\pip.exe"

& $VenvPy -m pip install --upgrade pip
& $VenvPip install -r (Join-Path $ProjectRoot "requirements-build.lock.txt")

if (-not $SkipToolFetch) {
    & (Join-Path $PSScriptRoot "fetch_tools.ps1") -ProjectRoot $ProjectRoot
}

Write-Host "[build] Running source pytest suite..."
$env:PYTHONPATH = Join-Path $ProjectRoot "src"
$env:QT_QPA_PLATFORM = "offscreen"
$env:PATH = "$(Join-Path $ProjectRoot 'tools\exiftool');$(Join-Path $ProjectRoot 'tools\ffmpeg');$env:PATH"
& $VenvPy -m pytest -v
if ($LASTEXITCODE -ne 0) { throw "Pytest suite failed! Aborting portable build." }

Write-Host "[build] Running PyInstaller --onedir build..."
if (Test-Path (Join-Path $ProjectRoot "dist")) { Remove-Item -Recurse -Force (Join-Path $ProjectRoot "dist") }
if (Test-Path (Join-Path $ProjectRoot "build\MetadataCleaner")) { Remove-Item -Recurse -Force (Join-Path $ProjectRoot "build\MetadataCleaner") }

& $VenvPy -m PyInstaller --noconfirm --clean (Join-Path $ProjectRoot "MetadataCleaner.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed!" }

$DistApp = Join-Path $ProjectRoot "dist\MetadataCleaner"
if (-not (Test-Path (Join-Path $DistApp "MetadataCleaner.exe"))) {
    throw "MetadataCleaner.exe was not generated!"
}

Write-Host "[build] Copying bundled tools, licenses, and documentation into portable layout..."
Copy-Item -Recurse -Force (Join-Path $ProjectRoot "tools") (Join-Path $DistApp "tools")
New-Item -ItemType Directory -Force -Path (Join-Path $DistApp "data") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $DistApp "licenses") | Out-Null
Copy-Item -Force (Join-Path $ProjectRoot "THIRD_PARTY_NOTICES.md") (Join-Path $DistApp "licenses\THIRD_PARTY_NOTICES.md")
Copy-Item -Force (Join-Path $ProjectRoot "FORMAT_SUPPORT.md") (Join-Path $DistApp "FORMAT_SUPPORT.md")

# Generate End-User README.txt
@"
Metadata Cleaner (Windows x64 Portable)
=======================================

HOW TO RUN
1. Right-click MetadataCleaner_Portable_Windows_x64.zip -> "Extract All..." to a normal folder
   (for example: C:\Tools\MetadataCleaner).
   Do NOT run MetadataCleaner.exe directly from inside the ZIP archive.
2. Open the extracted MetadataCleaner folder and double-click MetadataCleaner.exe.
3. Keep MetadataCleaner.exe together with the _internal\ and tools\ folders.
   Do not move MetadataCleaner.exe alone.

USAGE
- Drop files or folders onto the window (or click "Select files" / "Select folder").
- File formats are detected automatically and scanned locally without modifying originals.
- Click "Clean files". Cleaned copies are saved to a separate "Cleaned" subfolder by default.
- Double-click any row to inspect Before/After metadata, integrity checks, and warnings.

PRIVACY & SECURITY
- 100% offline local processing. No account, no telemetry, no cloud uploads.
- Original files are never overwritten by default.
- Because this build is unsigned, Windows SmartScreen may show a warning on first run.
  Verify the SHA-256 checksum in SHA256SUMS.txt against your trusted build source before running.
"@ | Set-Content -Encoding UTF8 (Join-Path $DistApp "README.txt")

# Generate BUILD_INFO.json
$PyVer = (& $VenvPy --version).Trim()
$BuildInfo = @{
    app_name = "Metadata Cleaner"
    version = "1.0.0"
    target_arch = "windows-x64"
    build_date_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    python_version = $PyVer
    packaging = "PyInstaller --onedir --windowed"
    pytest_status = "PASSED"
    signed = $false
}
$BuildInfo | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 (Join-Path $DistApp "BUILD_INFO.json")

# Package ZIP + SHA256SUMS.txt
& (Join-Path $PSScriptRoot "package_release.ps1") -ProjectRoot $ProjectRoot

# Run isolated frozen smoke test
& (Join-Path $PSScriptRoot "smoke_test.ps1") -ProjectRoot $ProjectRoot -VenvPython $VenvPy

Write-Host "[build] SUCCESS! Portable release ready in $ProjectRoot\release"
