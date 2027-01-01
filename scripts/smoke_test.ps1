<#
.SYNOPSIS
    Tests the frozen MetadataCleaner_Portable_Windows_x64.zip in an isolated Unicode/spaces folder
    with Python/FFmpeg/ExifTool stripped from PATH.
#>
[CmdletBinding()]
param(
    [string]$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path,
    [string]$VenvPython = "python"
)

$ErrorActionPreference = "Stop"
$ZipPath = Join-Path $ProjectRoot "release\MetadataCleaner_Portable_Windows_x64.zip"
if (-not (Test-Path $ZipPath)) { throw "Portable ZIP not found at $ZipPath" }

# Extract into a fresh path containing spaces and Unicode characters
$SmokeRoot = Join-Path $env:TEMP ("MC Smoke Test — Uji Portabel " + [guid]::NewGuid().ToString("N").Substring(0, 8))
$FixtureDir = Join-Path $SmokeRoot "fixtures"
$OutDir = Join-Path $SmokeRoot "output_cleaned"
New-Item -ItemType Directory -Force -Path $SmokeRoot, $FixtureDir, $OutDir | Out-Null

try {
    Write-Host "[smoke_test] Extracting portable ZIP to: $SmokeRoot"
    Expand-Archive -Path $ZipPath -DestinationPath $SmokeRoot -Force
    $Exe = Join-Path $SmokeRoot "MetadataCleaner\MetadataCleaner.exe"
    if (-not (Test-Path $Exe)) { throw "MetadataCleaner.exe not found inside extracted ZIP!" }

    # Generate synthetic test fixtures using build venv python
    Write-Host "[smoke_test] Generating synthetic fixtures..."
    $env:PYTHONPATH = Join-Path $ProjectRoot "src"
    & $VenvPython -c "from pathlib import Path; from tests.fixtures.generator import build_all_fixtures; build_all_fixtures(Path(r'$FixtureDir'))"

    # Strip developer tools from PATH to prove self-contained execution
    $OldPath = $env:PATH
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
    try {
        Write-Host "[smoke_test] Running frozen --self-test with isolated PATH..."
        & $Exe --self-test
        if ($LASTEXITCODE -ne 0) { throw "Frozen --self-test failed with code $LASTEXITCODE" }

        Write-Host "[smoke_test] Running frozen --clean on real JPEG, PNG, PDF, DOCX, MP4, MP3 fixtures..."
        $Targets = @(
            (Join-Path $FixtureDir "sample.jpg"),
            (Join-Path $FixtureDir "sample.png"),
            (Join-Path $FixtureDir "sample.pdf"),
            (Join-Path $FixtureDir "sample.docx"),
            (Join-Path $FixtureDir "sample.mp4"),
            (Join-Path $FixtureDir "sample.mp3")
        )
        & $Exe --clean @Targets --output-dir $OutDir --report (Join-Path $SmokeRoot "smoke_report.json")
        if ($LASTEXITCODE -ne 0) { throw "Frozen --clean failed with code $LASTEXITCODE" }

        $Report = Get-Content -Raw (Join-Path $SmokeRoot "smoke_report.json") | ConvertFrom-Json
        foreach ($f in $Report.files) {
            if ($f.status -ne "Cleaned & Verified") {
                throw "Fixture $($f.input_path) did not reach 'Cleaned & Verified' (got: $($f.status))"
            }
        }
        Write-Host "[smoke_test] PASS: All $($Report.files.Count) frozen end-to-end fixtures Cleaned & Verified!"
    } finally {
        $env:PATH = $OldPath
    }
} finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $SmokeRoot
}
