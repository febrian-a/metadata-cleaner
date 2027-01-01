[CmdletBinding()]
param(
    [string]$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path,
    [string]$VenvPython = "python"
)

$ErrorActionPreference = "Stop"
$ZipPath = Join-Path $ProjectRoot "release\MetadataCleaner_Portable_Windows_x64.zip"
if (-not (Test-Path $ZipPath)) { throw "Portable ZIP not found at $ZipPath" }

# Fresh path with spaces and standard Latin characters
$SmokeRoot = Join-Path $env:TEMP ("MC Smoke Test - Uji Portabel " + [guid]::NewGuid().ToString("N").Substring(0, 8))
$FixtureDir = Join-Path $SmokeRoot "fixtures"
$OutDir = Join-Path $SmokeRoot "output_cleaned"
$SelfLog = Join-Path $SmokeRoot "self_test.json"
$SelfErr = Join-Path $SmokeRoot "self_test.err"
$CleanLog = Join-Path $SmokeRoot "clean.json"
$CleanErr = Join-Path $SmokeRoot "clean.err"
$ReportPath = Join-Path $SmokeRoot "smoke_report.json"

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
    if ($LASTEXITCODE -ne 0) { throw "Fixture generation failed!" }

    # Strip developer tools from PATH to prove self-contained execution
    $OldPath = $env:PATH
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
    try {
        Write-Host "[smoke_test] Running frozen --self-test with isolated PATH..."
        $p1 = Start-Process -FilePath $Exe -ArgumentList @("--self-test") -Wait -PassThru -NoNewWindow -RedirectStandardOutput $SelfLog -RedirectStandardError $SelfErr
        if (Test-Path $SelfLog) { Get-Content $SelfLog | Write-Host }
        if (Test-Path $SelfErr) { Get-Content $SelfErr | Write-Host }
        if ($p1.ExitCode -ne 0) { throw "Frozen --self-test failed with code $($p1.ExitCode)" }

        Write-Host "[smoke_test] Running frozen --clean on real JPEG, PNG, PDF, DOCX, MP4, MP3 fixtures..."
        $cleanArgs = @(
            "--clean",
            "`"$(Join-Path $FixtureDir 'sample.jpg')`"",
            "`"$(Join-Path $FixtureDir 'sample.png')`"",
            "`"$(Join-Path $FixtureDir 'sample.pdf')`"",
            "`"$(Join-Path $FixtureDir 'sample.docx')`"",
            "`"$(Join-Path $FixtureDir 'sample.mp4')`"",
            "`"$(Join-Path $FixtureDir 'sample.mp3')`"",
            "--output-dir", "`"$OutDir`"",
            "--report", "`"$ReportPath`""
        )
        $p2 = Start-Process -FilePath $Exe -ArgumentList $cleanArgs -Wait -PassThru -NoNewWindow -RedirectStandardOutput $CleanLog -RedirectStandardError $CleanErr
        if (Test-Path $CleanErr) { Get-Content $CleanErr | Write-Host }
        if ($p2.ExitCode -ne 0) { throw "Frozen --clean failed with code $($p2.ExitCode)" }

        if (-not (Test-Path $ReportPath)) { throw "Expected smoke report not found at $ReportPath" }
        $Report = Get-Content -Raw $ReportPath | ConvertFrom-Json
        if ($Report.files.Count -lt 6) { throw "Expected 6 cleaned fixtures, got $($Report.files.Count)" }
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
