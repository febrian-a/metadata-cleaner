# Building Metadata Cleaner (Windows x64 Portable)

> **Why a Windows build host is required:** PyInstaller does not cross-compile Windows `.exe` binaries from Linux. The portable ZIP (`MetadataCleaner_Portable_Windows_x64.zip`) must be built on Windows x64 (locally or via the included GitHub Actions workflow).

## Build Dependencies vs Runtime Dependencies

- **Build machine only**: Python 3.12 x64 (recommended; 3.11–3.13 compatible), internet access during build to install wheels (`requirements-build.lock.txt`) and download official binaries (`tools-lock.json`), PowerShell 5.1+ / `pwsh`.
- **End user machine (runtime)**: **Zero installations required.** Python, PySide6/Qt, pikepdf/qpdf, Pillow, Mutagen, defusedxml, ExifTool (`exiftool.exe` + `exiftool_files/`), and FFmpeg/FFprobe LGPL are all bundled inside `MetadataCleaner_Portable_Windows_x64.zip`.

---

## Option A — One-Click Build on Windows 10/11 x64

1. Extract `MetadataCleaner_Source.zip`.
2. Ensure **Python 3.12 x64** is installed and on `PATH` (from https://www.python.org/downloads/windows/).
3. Double-click **`Build_Portable.bat`** (or run `powershell -ExecutionPolicy Bypass -File scripts\build_portable.ps1`).
4. The script automatically:
   - Creates a clean `.venv-build` virtual environment and installs `requirements-build.lock.txt`.
   - Runs `scripts\fetch_tools.ps1` to download and SHA-256 verify official ExifTool 13.72 (64-bit), FFmpeg LGPL win64 static (`ffmpeg.exe` + `ffprobe.exe`), and optional `c2patool`.
   - Runs the full `pytest` suite (aborts if any test fails).
   - Builds the PyInstaller `--onedir --windowed` bundle via `MetadataCleaner.spec`.
   - Packages `release\MetadataCleaner_Portable_Windows_x64.zip` and `release\SHA256SUMS.txt`.
   - Runs `scripts\smoke_test.ps1` on the extracted portable ZIP inside a Unicode/spaces path with Python/FFmpeg/ExifTool stripped from `PATH`.

---

## Option B — Automated Build via GitHub Actions (No Local Windows Required)

1. Push the contents of `MetadataCleaner_Source.zip` to a private or public GitHub repository.
2. Open the **Actions** tab and run **Build Windows x64 Portable** (`.github/workflows/windows-portable.yml`).
3. Download the generated artifact **`MetadataCleaner_Portable_Windows_x64`**, which contains:
   - `MetadataCleaner_Portable_Windows_x64.zip`
   - `SHA256SUMS.txt`

---

## Troubleshooting

- **PowerShell execution policy blocks script**: Use `Build_Portable.bat` or run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_portable.ps1`.
- **SmartScreen warning on first launch**: Unsigned Windows executables trigger SmartScreen by default. Do not disable Windows security; verify the SHA-256 hash against `SHA256SUMS.txt` from your own build or CI run.
- **ExifTool or FFmpeg download blocked by corporate firewall**: Place `exiftool.exe` + `exiftool_files/` under `tools\exiftool\` and `ffmpeg.exe` + `ffprobe.exe` under `tools\ffmpeg\`, then run `.\scripts\build_portable.ps1 -SkipToolFetch`.
