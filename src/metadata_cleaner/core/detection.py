"""Automatic file format detection via magic bytes and structural parsing.

File extension is treated only as a secondary hint. Never executes files or extracts
ZIP entries to disk. Handles zero-byte, truncated, unknown, renamed, and extensionless files.
"""

from __future__ import annotations

import json
import struct
import zipfile
from pathlib import Path

from metadata_cleaner.core.models import DetectionResult
from metadata_cleaner.utils.resources import find_bundled_tool
from metadata_cleaner.utils.safe_zip import UnsafeZipError, inspect_zip_safety
from metadata_cleaner.utils.subprocesses import run_safe_subprocess

# Canonical extension mapping per format_id
FORMAT_META: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    # format_id: (display_name, category, mime_type, valid_extensions)
    "jpeg": ("JPEG", "Images", "image/jpeg", (".jpg", ".jpeg", ".jpe")),
    "png": ("PNG", "Images", "image/png", (".png",)),
    "webp": ("WebP", "Images", "image/webp", (".webp",)),
    "gif": ("GIF", "Images", "image/gif", (".gif",)),
    "tiff": ("TIFF", "Images", "image/tiff", (".tif", ".tiff")),
    "bmp": ("BMP", "Images", "image/bmp", (".bmp",)),
    "heif": ("HEIF/HEIC", "Images", "image/heif", (".heic", ".heif")),
    "avif": ("AVIF", "Images", "image/avif", (".avif",)),
    "pdf": ("PDF", "PDF", "application/pdf", (".pdf",)),
    "docx": ("DOCX", "Documents", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", (".docx",)),
    "xlsx": ("XLSX", "Spreadsheets", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", (".xlsx",)),
    "pptx": ("PPTX", "Presentations", "application/vnd.openxmlformats-officedocument.presentationml.presentation", (".pptx",)),
    "docm": ("DOCM (Macro)", "Documents", "application/vnd.ms-word.document.macroEnabled.12", (".docm",)),
    "xlsm": ("XLSM (Macro)", "Spreadsheets", "application/vnd.ms-excel.sheet.macroEnabled.12", (".xlsm",)),
    "pptm": ("PPTM (Macro)", "Presentations", "application/vnd.ms-powerpoint.presentation.macroEnabled.12", (".pptm",)),
    "ole_legacy": ("Legacy Office (OLE)", "Documents", "application/x-ole-storage", (".doc", ".xls", ".ppt")),
    "mp4": ("MP4", "Video", "video/mp4", (".mp4",)),
    "mov": ("MOV", "Video", "video/quicktime", (".mov",)),
    "m4v": ("M4V", "Video", "video/x-m4v", (".m4v",)),
    "mkv": ("MKV", "Video", "video/x-matroska", (".mkv",)),
    "webm": ("WebM", "Video", "video/webm", (".webm",)),
    "avi": ("AVI", "Video", "video/x-msvideo", (".avi",)),
    "mp3": ("MP3", "Audio", "audio/mpeg", (".mp3",)),
    "flac": ("FLAC", "Audio", "audio/flac", (".flac",)),
    "wav": ("WAV", "Audio", "audio/wav", (".wav",)),
    "m4a": ("M4A", "Audio", "audio/mp4", (".m4a",)),
    "ogg": ("OGG", "Audio", "audio/ogg", (".ogg", ".oga", ".opus")),
    "zip": ("ZIP Archive", "Archive", "application/zip", (".zip",)),
    "unknown": ("Unknown", "Unknown", "application/octet-stream", ()),
}

PRIORITY_CLEAN_FORMATS = {
    "jpeg",
    "png",
    "webp",
    "docx",
    "xlsx",
    "pptx",
    "pdf",
    "mp4",
    "mov",
    "mkv",
    "webm",
    "mp3",
    "flac",
    "wav",
    "m4a",
}

INSPECT_ONLY_FORMATS = {"docm", "xlsm", "pptm", "ole_legacy", "gif", "tiff", "bmp", "heif", "avif", "ogg", "m4v", "avi"}


def _build_result(
    format_id: str,
    actual_ext: str,
    *,
    warnings: list[str] | None = None,
    details: dict | None = None,
    force_unsupported: bool = False,
) -> DetectionResult:
    display_name, category, mime_type, valid_exts = FORMAT_META.get(
        format_id, FORMAT_META["unknown"]
    )
    canonical_ext = valid_exts[0] if valid_exts else ""
    actual_lower = actual_ext.lower()
    mismatch = False
    suggested = None
    warn_list = list(warnings or [])

    if valid_exts and actual_lower not in valid_exts:
        mismatch = True
        suggested = canonical_ext
        if actual_lower:
            warn_list.append(
                f"Extension mismatch: file has '{actual_lower}' but content is {display_name}. "
                f"Suggested output extension: '{canonical_ext}'."
            )
        else:
            warn_list.append(
                f"File has no extension; detected as {display_name}. "
                f"Suggested output extension: '{canonical_ext}'."
            )

    inspect_only = format_id in INSPECT_ONLY_FORMATS
    is_supported = (format_id in PRIORITY_CLEAN_FORMATS) and not force_unsupported

    return DetectionResult(
        format_id=format_id,
        display_name=display_name,
        category=category,
        mime_type=mime_type,
        canonical_ext=canonical_ext,
        actual_ext=actual_lower,
        extension_mismatch=mismatch,
        suggested_ext=suggested,
        is_supported=is_supported,
        inspect_only=inspect_only,
        warnings=warn_list,
        details=details or {},
    )


def _detect_isobmff(header: bytes, path: Path) -> tuple[str, dict]:
    """Parse ISO BMFF `ftyp` box and classify MP4 / MOV / M4A / M4V / HEIF / AVIF."""
    if len(header) < 12 or header[4:8] != b"ftyp":
        return "unknown", {}

    box_size = struct.unpack(">I", header[0:4])[0]
    if box_size < 12 or box_size > 4096:
        box_size = min(len(header), 64)

    major_brand = header[8:12].decode("ascii", errors="replace").strip()
    compat_brands: list[str] = []
    pos = 16
    limit = min(box_size, len(header))
    while pos + 4 <= limit:
        b = header[pos : pos + 4].decode("ascii", errors="replace").strip()
        if b:
            compat_brands.append(b)
        pos += 4

    all_brands = {major_brand} | set(compat_brands)
    details = {"major_brand": major_brand, "compatible_brands": compat_brands}

    heif_brands = {"heic", "heix", "hevc", "hevx", "mif1", "msf1", "heis", "heim"}
    avif_brands = {"avif", "avis"}

    if major_brand in avif_brands or (all_brands & avif_brands):
        return "avif", details
    if major_brand in heif_brands or (all_brands & heif_brands):
        return "heif", details
    if major_brand == "M4A" or ("M4A" in all_brands and "mp42" not in all_brands and "isom" not in all_brands):
        return "m4a", details
    if major_brand == "qt":
        return "mov", details
    if major_brand == "M4V":
        return "m4v", details

    # Disambiguate audio-only M4A vs video MP4 via ffprobe if available
    if major_brand in {"isom", "iso2", "mp41", "mp42", "avc1", "M4A", "dash"}:
        ffprobe = find_bundled_tool("ffprobe")
        if ffprobe:
            res = run_safe_subprocess(
                [
                    str(ffprobe),
                    "-v",
                    "quiet",
                    "-print_format",
                    "json",
                    "-show_streams",
                    str(path),
                ],
                timeout_seconds=15.0,
            )
            if res.returncode == 0 and res.stdout:
                try:
                    info = json.loads(res.stdout.decode("utf-8", errors="replace"))
                    streams = info.get("streams", [])
                    has_video = any(
                        s.get("codec_type") == "video"
                        and not (s.get("disposition", {}).get("attached_pic") == 1)
                        for s in streams
                    )
                    has_audio = any(s.get("codec_type") == "audio" for s in streams)
                    details["stream_count"] = len(streams)
                    if has_audio and not has_video and (major_brand == "M4A" or "M4A" in all_brands or path.suffix.lower() == ".m4a"):
                        return "m4a", details
                    if has_video:
                        return "mp4", details
                    if has_audio and not has_video:
                        return "m4a", details
                except (ValueError, KeyError):
                    pass
        if major_brand == "M4A" or "M4A" in all_brands:
            return "m4a", details
        return "mp4", details

    return "unknown", details


def _detect_ebml(header: bytes) -> tuple[str, dict]:
    """Detect EBML DocType for MKV / WebM without treating arbitrary EBML as supported."""
    # Look for DocType element ID 0x42 0x82 in the initial EBML header (first 128 bytes)
    window = header[:128]
    idx = window.find(b"\x42\x82")
    if idx != -1 and idx + 3 < len(window):
        size_byte = window[idx + 2]
        # VINT 1-byte length (MSB 1xxxxxx)
        if size_byte & 0x80:
            length = size_byte & 0x7F
            doctype_bytes = window[idx + 3 : idx + 3 + length]
            doctype = doctype_bytes.decode("ascii", errors="replace").strip("\x00").lower()
            if doctype == "matroska":
                return "mkv", {"ebml_doctype": "matroska"}
            if doctype == "webm":
                return "webm", {"ebml_doctype": "webm"}
            return "unknown", {"ebml_doctype": doctype}
    return "unknown", {"ebml_doctype": "unrecognized"}


def _detect_zip_or_ooxml(path: Path) -> tuple[str, list[str], dict]:
    """Safely inspect ZIP central directory to distinguish DOCX/XLSX/PPTX from plain ZIP."""
    warnings: list[str] = []
    try:
        report = inspect_zip_safety(path)
    except UnsafeZipError as exc:
        return "unknown", [f"ZIP safety check failed ({exc.code}): {exc.message}"], {"zip_error": exc.code}

    names = set(n.replace("\\", "/") for n in report.entry_names)
    if "[Content_Types].xml" not in names:
        return "zip", ["Plain ZIP archive is not a supported Office OOXML document."], {"entry_count": report.entry_count}

    has_macro = any(n.lower().endswith("vbaproject.bin") for n in names)
    has_word = any(n.startswith("word/") for n in names)
    has_xl = any(n.startswith("xl/") for n in names)
    has_ppt = any(n.startswith("ppt/") for n in names)

    details = {"entry_count": report.entry_count, "has_macro": has_macro}
    if has_word:
        if has_macro:
            warnings.append("Macro-enabled Word document (DOCM) detected; Safe Clean is disabled for safety.")
            return "docm", warnings, details
        return "docx", warnings, details
    if has_xl:
        if has_macro:
            warnings.append("Macro-enabled Excel workbook (XLSM) detected; Safe Clean is disabled for safety.")
            return "xlsm", warnings, details
        return "xlsx", warnings, details
    if has_ppt:
        if has_macro:
            warnings.append("Macro-enabled PowerPoint deck (PPTM) detected; Safe Clean is disabled for safety.")
            return "pptm", warnings, details
        return "pptx", warnings, details

    return "zip", ["ZIP package contains [Content_Types].xml but no recognized Word/Excel/PowerPoint parts."], details


def _is_mp3_frame_sync(header: bytes) -> bool:
    """Validate an MPEG audio frame sync header (not just arbitrary 0xFF 0xE0 bytes)."""
    if len(header) < 4:
        return False
    b0, b1, b2 = header[0], header[1], header[2]
    if b0 != 0xFF or (b1 & 0xE0) != 0xE0:
        return False
    version = (b1 >> 3) & 0x03
    layer = (b1 >> 1) & 0x03
    bitrate_idx = (b2 >> 4) & 0x0F
    samplerate_idx = (b2 >> 2) & 0x03
    # version != 1 (reserved), layer == 1 (Layer III = MP3), bitrate != 15, samplerate != 3
    return version != 1 and layer == 1 and bitrate_idx not in (0, 15) and samplerate_idx != 3


def detect_format(path: Path) -> DetectionResult:
    """Detect actual file format from magic bytes and container structure."""
    actual_ext = path.suffix
    try:
        size = path.stat().st_size
    except OSError as exc:
        return _build_result(
            "unknown",
            actual_ext,
            warnings=[f"Cannot read file metadata: {exc}"],
            force_unsupported=True,
        )

    if size == 0:
        return _build_result(
            "unknown",
            actual_ext,
            warnings=["File is empty (0 bytes)."],
            details={"size": 0},
            force_unsupported=True,
        )

    try:
        with path.open("rb") as f:
            header = f.read(4096)
    except OSError as exc:
        return _build_result(
            "unknown",
            actual_ext,
            warnings=[f"Cannot open file for reading: {exc}"],
            force_unsupported=True,
        )

    if len(header) < 4:
        return _build_result(
            "unknown",
            actual_ext,
            warnings=["File is truncated (< 4 bytes)."],
            force_unsupported=True,
        )

    # 1. JPEG
    if header.startswith(b"\xFF\xD8\xFF"):
        if size < 16:
            return _build_result(
                "jpeg",
                actual_ext,
                warnings=["JPEG file appears truncated."],
                force_unsupported=True,
            )
        return _build_result("jpeg", actual_ext)

    # 2. PNG
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        if size < 33:
            return _build_result(
                "png",
                actual_ext,
                warnings=["PNG file appears truncated."],
                force_unsupported=True,
            )
        return _build_result("png", actual_ext)

    # 3. RIFF (WebP, WAV, AVI)
    if header.startswith(b"RIFF") and len(header) >= 12:
        fourcc = header[8:12]
        if fourcc == b"WEBP":
            return _build_result("webp", actual_ext)
        if fourcc == b"WAVE":
            return _build_result("wav", actual_ext)
        if fourcc == b"AVI ":
            return _build_result(
                "avi",
                actual_ext,
                warnings=["AVI is inspect-only in this release."],
                force_unsupported=True,
            )

    # 4. GIF
    if header.startswith((b"GIF87a", b"GIF89a")):
        return _build_result(
            "gif",
            actual_ext,
            warnings=["GIF is inspect-only in Release 1."],
            force_unsupported=True,
        )

    # 5. TIFF
    if header.startswith((b"II*\x00", b"MM\x00*")):
        return _build_result(
            "tiff",
            actual_ext,
            warnings=["TIFF is inspect-only in Release 1."],
            force_unsupported=True,
        )

    # 6. BMP
    if header.startswith(b"BM") and len(header) >= 18:
        return _build_result(
            "bmp",
            actual_ext,
            warnings=["BMP is inspect-only in Release 1."],
            force_unsupported=True,
        )

    # 7. PDF (allow optional leading bytes within first 1024 bytes per PDF spec)
    if b"%PDF-" in header[:1024]:
        return _build_result("pdf", actual_ext)

    # 8. ZIP / OOXML
    if header.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        fmt, warns, details = _detect_zip_or_ooxml(path)
        return _build_result(fmt, actual_ext, warnings=warns, details=details)

    # 9. OLE / CFB (Legacy DOC/XLS/PPT)
    if header.startswith(b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"):
        return _build_result(
            "ole_legacy",
            actual_ext,
            warnings=[
                "Legacy OLE/CFB Office format (DOC/XLS/PPT) is not OOXML ZIP and is unsupported for Safe Clean."
            ],
            force_unsupported=True,
        )

    # 10. EBML (MKV / WebM)
    if header.startswith(b"\x1A\x45\xDF\xA3"):
        fmt, details = _detect_ebml(header)
        warns = [] if fmt in ("mkv", "webm") else ["Unrecognized EBML container DocType."]
        return _build_result(fmt, actual_ext, warnings=warns, details=details)

    # 11. ISO BMFF (MP4 / MOV / M4A / M4V / HEIF / AVIF)
    if len(header) >= 12 and header[4:8] == b"ftyp":
        fmt, details = _detect_isobmff(header, path)
        warns = []
        if fmt in ("heif", "avif", "m4v"):
            warns.append(f"{fmt.upper()} is inspect-only in Release 1.")
        return _build_result(fmt, actual_ext, warnings=warns, details=details)

    # 12. FLAC
    if header.startswith(b"fLaC"):
        return _build_result("flac", actual_ext)

    # 13. OGG
    if header.startswith(b"OggS"):
        return _build_result(
            "ogg",
            actual_ext,
            warnings=["OGG is inspect-only in Release 1."],
            force_unsupported=True,
        )

    # 14. MP3 (ID3v2 tag or MPEG Layer III frame sync)
    if header.startswith(b"ID3") or _is_mp3_frame_sync(header):
        return _build_result("mp3", actual_ext)

    return _build_result(
        "unknown",
        actual_ext,
        warnings=["Unrecognized or unsupported file format."],
        force_unsupported=True,
    )
