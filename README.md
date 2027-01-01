# Metadata Cleaner

Local-first, offline, monochrome desktop application to inspect, clean, and verify metadata across images, Office documents, PDFs, videos, and audio files — without overwriting original files.

## Key Principles

- **100% Local & Offline**: No accounts, no telemetry, no analytics, no cloud uploads, no network calls at runtime.
- **Originals Preserved**: Cleaned copies are written to a separate `Cleaned` subfolder (or custom folder) with deterministic collision handling (`_cleaned`, `_cleaned_2`, ...).
- **Automatic Format Detection**: Detects actual file format from magic bytes and container structure rather than trusting file extensions.
- **Content Preservation First**: Uses format-native, non-destructive operations (ExifTool per-format policies, package-level OOXML editing, pikepdf/qpdf full rewrite, FFmpeg `-c copy` stream copy, Mutagen tag editing). Never silently re-encodes media or rasterizes PDFs.
- **Honest Verification**: Re-scans outputs after cleaning, checks structural/content integrity, and reports `Cleaned & Verified`, `No removable metadata`, `Partial`, `Unsupported`, `Failed`, or `Cancelled`.

## Quick Start (End Users — Windows Portable Build)

> **Note:** If you downloaded `MetadataCleaner_Source.zip`, it contains source code and build scripts — not a pre-built `.exe`. Follow `BUILD.md` (one-click `Build_Portable.bat` on Windows x64 or GitHub Actions workflow) to produce `MetadataCleaner_Portable_Windows_x64.zip`.

1. Extract `MetadataCleaner_Portable_Windows_x64.zip` to a regular folder (do not run from inside the ZIP).
2. Open the extracted `MetadataCleaner` folder and double-click `MetadataCleaner.exe`.
3. Drop files or folders onto the window (or click **Select files** / **Select folder**).
4. Review detected metadata and click **Clean files**.
5. Double-click any row to inspect Before/After tags, integrity checks, C2PA status, and warnings, or click **Open output folder** / **Export report**.

## CLI Usage

```bash
python -m metadata_cleaner --self-test
python -m metadata_cleaner --scan path/to/file.jpg
python -m metadata_cleaner --clean path/to/folder --output-dir path/to/out --report report.json
```

## Documentation

- `BUILD.md` — How to build `MetadataCleaner_Portable_Windows_x64.zip` locally or via GitHub Actions.
- `FORMAT_SUPPORT.md` — Format capability matrix, preservation guarantees, and known limitations.
- `TEST_REPORT.md` — Actual executed test results and untested Windows frozen items.
- `THIRD_PARTY_NOTICES.md` — Third-party library and binary licenses.
