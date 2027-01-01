# Test Report — Metadata Cleaner v1.0.0

## Test Execution Environment (Actual)

- **Host OS**: Linux x86_64 (`Linux 6.12.105+`, Debian 12 sandbox)
- **Python**: 3.11.2
- **Runtime / Test Dependencies Executed**:
  - `PySide6 6.12.1` (`QT_QPA_PLATFORM=offscreen`, `pytest-qt 4.5.0`)
  - `pikepdf 10.21.0` (qpdf)
  - `Pillow 13.0.0`
  - `mutagen 1.48.1`
  - `defusedxml 0.7.1`, `lxml 5.3.1`
  - `ExifTool 12.57` (system Linux binary)
  - `FFmpeg 5.1.9` / `ffprobe 5.1.9` (system Linux binary)
  - `c2patool`: not installed in Linux sandbox (C2PA status reported honestly as `Unsupported`)
- **Command Executed**: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src python3 -m pytest -v`

## Actual Test Results Summary

**Total Executed**: 32 tests — **32 PASSED, 0 FAILED** (8.08s)

| Suite | Test Case | Status | Notes |
|---|---|---|---|
| Detection | `test_detect_priority_formats` (all 15 priority formats) | **PASS** | Magic-byte + structural parsing |
| Detection | `test_detect_renamed_and_extensionless` | **PASS** | Disguised `.txt` JPEG & extensionless PNG flagged with suggested extension |
| Detection | `test_detect_unsupported_and_malformed` | **PASS** | Plain ZIP, OLE legacy `.doc`, `.docm` macro, 0-byte, truncated, unknown |
| Cleaning | `test_clean_and_verify_priority_format` (`jpeg`, `png`, `webp`, `docx`, `xlsx`, `pptx`, `pdf`, `mp4`, `mov`, `mkv`, `webm`, `mp3`, `flac`, `wav`, `m4a`) | **PASS** (15/15) | Canary metadata removed, original SHA-256 unchanged, all integrity checks passed |
| Cleaning | `test_idempotence_second_run_no_removable_metadata` | **PASS** | Second run returns `No removable metadata` without redundant copy |
| Cleaning | `test_unicode_filename_and_collision_resolution` | **PASS** | Indonesian Unicode filename + `_cleaned_2` collision resolution |
| Cleaning | `test_signed_and_encrypted_files_skipped_safely` | **PASS** | Encrypted PDF, signed PDF, signed DOCX, macro DOCM safely skipped |
| Preservation | `test_png_lossless_pixel_and_alpha_preserved` | **PASS** | 0 pixel delta verified with `ImageChops.difference` |
| Preservation | `test_xlsx_formula_and_cached_value_preserved_byte_for_byte` | **PASS** | `xl/worksheets/sheet1.xml` SHA-256 identical; `SUM(1,2)` intact |
| Preservation | `test_ooxml_advanced_removes_custom_properties_cleanly` | **PASS** | `docProps/custom.xml` removed and `_rels/.rels` pruned cleanly |
| Preservation | `test_audio_cover_art_and_replaygain_preserved_in_safe_mode` | **PASS** | MP3 `APIC` cover art & FLAC `replaygain_track_gain` preserved |
| Resilience | `test_zip_safety_guards` | **PASS** | Path traversal, excessive compression ratio, duplicate entries rejected |
| Resilience | `test_filename_starting_with_dash_handled_safely` | **PASS** | `--` separator prevents ExifTool flag injection |
| Resilience | `test_report_escaping_and_privacy_defaults` | **PASS** | CSV formula escaping, HTML escaping, raw values omitted by default |
| Resilience | `test_staging_dir_creation_and_cleanup` | **PASS** | Job staging cleanup & dead-PID orphan cleanup verified |
| CLI | `test_cli_self_test_scan_and_clean` | **PASS** | `--self-test`, `--scan`, `--clean`, JSON report export verified |
| GUI | `test_main_window_initial_empty_state_and_theme_toggle` | **PASS** | Empty state, title `Metadata Cleaner`, Light/Dark toggle |
| GUI | `test_main_window_scan_and_clean_flow_real_pipeline` | **PASS** | Background Qt scan & clean workers against real engines + DetailDialog |

## Untested / Platform-Blocked Items (Honest Status)

| Test Area | Status | Reason |
|---|---|---|
| Windows 11 x64 Frozen PyInstaller Build (`MetadataCleaner.exe`) | **NOT RUN** | Sandbox host is Linux x86_64; PyInstaller cannot cross-compile Windows `.exe` from Linux. Build scripts & GitHub Actions workflow provided. |
| Windows 10 22H2 x64 Clean VM Offline Test | **NOT RUN** | No Windows VM available in this Linux sandbox. |
| Windows DPI Scaling (100%–200%) visual inspection | **NOT RUN** | Requires Windows desktop session. |
| C2PA Manifest Removal end-to-end with `c2patool` | **NOT RUN** | `c2patool` binary not present in Linux sandbox; C2PA reports `Unsupported` honestly. |
| Multi-GB (e.g. 4 GiB+) video stress test | **NOT RUN** | Synthetic short video fixtures tested; streaming I/O and disk-space preflight implemented. |
