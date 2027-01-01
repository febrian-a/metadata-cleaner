"""Dynamic capability registry derived from actual runtime engine availability."""

from __future__ import annotations

from dataclasses import dataclass, field

from metadata_cleaner.core.detection import FORMAT_META
from metadata_cleaner.utils.resources import find_bundled_tool


@dataclass(frozen=True)
class FormatCapability:
    format_id: str
    display_name: str
    category: str
    mime_type: str
    extensions: tuple[str, ...]
    scan_available: bool
    clean_available: bool
    preservation_notes: str
    c2pa_support: str
    known_limits: str
    engine_name: str
    engine_healthy: bool
    health_detail: str = ""


def _check_python_module(module_name: str) -> tuple[bool, str]:
    try:
        mod = __import__(module_name)
        ver = getattr(mod, "__version__", getattr(mod, "version_string", "installed"))
        return True, str(ver)
    except ImportError:
        return False, "not installed"


def get_engine_health() -> dict[str, dict[str, str | bool]]:
    exiftool_path = find_bundled_tool("exiftool")
    ffmpeg_path = find_bundled_tool("ffmpeg")
    ffprobe_path = find_bundled_tool("ffprobe")
    c2pa_path = find_bundled_tool("c2patool")
    pikepdf_ok, pikepdf_ver = _check_python_module("pikepdf")
    pillow_ok, pillow_ver = _check_python_module("PIL")
    mutagen_ok, mutagen_ver = _check_python_module("mutagen")
    defused_ok, defused_ver = _check_python_module("defusedxml")

    return {
        "exiftool": {
            "available": exiftool_path is not None,
            "path": str(exiftool_path) if exiftool_path else "",
        },
        "ffmpeg": {
            "available": ffmpeg_path is not None,
            "path": str(ffmpeg_path) if ffmpeg_path else "",
        },
        "ffprobe": {
            "available": ffprobe_path is not None,
            "path": str(ffprobe_path) if ffprobe_path else "",
        },
        "c2patool": {
            "available": c2pa_path is not None,
            "path": str(c2pa_path) if c2pa_path else "",
        },
        "pikepdf": {"available": pikepdf_ok, "version": pikepdf_ver},
        "pillow": {"available": pillow_ok, "version": pillow_ver},
        "mutagen": {"available": mutagen_ok, "version": mutagen_ver},
        "defusedxml": {"available": defused_ok, "version": defused_ver},
    }


def build_capability_registry() -> dict[str, FormatCapability]:
    health = get_engine_health()
    exiftool_ok = bool(health["exiftool"]["available"])
    ffmpeg_ok = bool(health["ffmpeg"]["available"]) and bool(health["ffprobe"]["available"])
    pikepdf_ok = bool(health["pikepdf"]["available"])
    mutagen_ok = bool(health["mutagen"]["available"])
    ooxml_ok = bool(health["defusedxml"]["available"])
    c2pa_ok = bool(health["c2patool"]["available"])

    c2pa_img_note = "Inspect via c2patool (offline)" if c2pa_ok else "Unsupported (c2patool not bundled)"

    specs: list[tuple[str, bool, bool, str, str, str, str, bool]] = [
        (
            "jpeg",
            exiftool_ok,
            exiftool_ok,
            "Preserves image payload, ICC profile, Orientation, ColorSpace.",
            c2pa_img_note,
            "Does not remove visual watermarks or non-metadata steganography.",
            "ImageEngine (ExifTool + Pillow)",
            exiftool_ok,
        ),
        (
            "png",
            exiftool_ok,
            exiftool_ok,
            "Preserves pixel data, alpha, ICC/sRGB/gAMA/cHRM/pHYs chunks.",
            c2pa_img_note,
            "Does not re-encode pixels; unknown private ancillary chunks may remain.",
            "ImageEngine (ExifTool + Pillow)",
            exiftool_ok,
        ),
        (
            "webp",
            exiftool_ok,
            exiftool_ok,
            "Preserves RIFF structure, alpha, animation, ICC profile.",
            c2pa_img_note,
            "Does not re-encode frames.",
            "ImageEngine (ExifTool + Pillow)",
            exiftool_ok,
        ),
        (
            "docx",
            ooxml_ok,
            ooxml_ok,
            "Package-level edit; preserves document.xml, styles, media, relationships.",
            "Not applicable",
            "Signed, encrypted, or macro-enabled (DOCM) files are skipped. Tracked changes are not auto-accepted.",
            "OOXMLEngine (zipfile + defusedxml)",
            ooxml_ok,
        ),
        (
            "xlsx",
            ooxml_ok,
            ooxml_ok,
            "Package-level edit; preserves worksheets, formulas, cached values, charts.",
            "Not applicable",
            "Signed, encrypted, or macro-enabled (XLSM) files are skipped.",
            "OOXMLEngine (zipfile + defusedxml)",
            ooxml_ok,
        ),
        (
            "pptx",
            ooxml_ok,
            ooxml_ok,
            "Package-level edit; preserves slides, notes, layouts, media, charts.",
            "Not applicable",
            "Signed, encrypted, or macro-enabled (PPTM) files are skipped.",
            "OOXMLEngine (zipfile + defusedxml)",
            ooxml_ok,
        ),
        (
            "pdf",
            pikepdf_ok,
            pikepdf_ok,
            "Full rewrite via qpdf/pikepdf; preserves pages, text, fonts, links, annotations, forms.",
            c2pa_img_note,
            "Encrypted/signed PDFs are skipped. Not a redaction tool; visible page content is unchanged.",
            "PDFEngine (pikepdf/qpdf)",
            pikepdf_ok,
        ),
        (
            "mp4",
            ffmpeg_ok,
            ffmpeg_ok,
            "FFmpeg stream copy (-c copy); preserves video/audio/subtitle streams, chapters, rotation.",
            c2pa_img_note,
            "Codec bitstream SEI/user data or proprietary UUID boxes may remain unchecked; container muxer tags reported.",
            "VideoEngine (FFmpeg + ffprobe)",
            ffmpeg_ok,
        ),
        (
            "mov",
            ffmpeg_ok,
            ffmpeg_ok,
            "FFmpeg stream copy (-c copy); preserves tracks, rotation, chapters.",
            c2pa_img_note,
            "QuickTime vendor atoms or bitstream SEI may remain unchecked.",
            "VideoEngine (FFmpeg + ffprobe)",
            ffmpeg_ok,
        ),
        (
            "mkv",
            ffmpeg_ok,
            ffmpeg_ok,
            "FFmpeg stream copy (-c copy); preserves tracks, subtitles, chapters, attachments.",
            "Not applicable",
            "Matroska muxer writing-app technical tags may be generated by container.",
            "VideoEngine (FFmpeg + ffprobe)",
            ffmpeg_ok,
        ),
        (
            "webm",
            ffmpeg_ok,
            ffmpeg_ok,
            "FFmpeg stream copy (-c copy); preserves VP8/VP9/AV1 video and Vorbis/Opus audio.",
            "Not applicable",
            "Matroska/WebM muxer technical tags may be generated by container.",
            "VideoEngine (FFmpeg + ffprobe)",
            ffmpeg_ok,
        ),
        (
            "mp3",
            mutagen_ok,
            mutagen_ok,
            "Tag-level edit via Mutagen; audio frames untouched. Preserves cover art/ReplayGain by default.",
            "Not applicable",
            "Does not re-encode audio.",
            "AudioEngine (Mutagen)",
            mutagen_ok,
        ),
        (
            "flac",
            mutagen_ok,
            mutagen_ok,
            "Vorbis comment edit via Mutagen; lossless PCM frames untouched. Preserves pictures/ReplayGain by default.",
            "Not applicable",
            "Does not re-encode audio.",
            "AudioEngine (Mutagen)",
            mutagen_ok,
        ),
        (
            "wav",
            mutagen_ok or ffmpeg_ok,
            mutagen_ok or ffmpeg_ok,
            "Preserves PCM audio stream, sample rate, channels, bit depth.",
            "Not applicable",
            "BWF/iXML chunks outside standard INFO/ID3 may require manual check.",
            "AudioEngine (Mutagen + FFmpeg)",
            mutagen_ok or ffmpeg_ok,
        ),
        (
            "m4a",
            mutagen_ok,
            mutagen_ok,
            "MP4 atom edit via Mutagen; audio stream untouched. Preserves cover art by default.",
            "Not applicable",
            "Does not re-encode audio.",
            "AudioEngine (Mutagen)",
            mutagen_ok,
        ),
    ]

    registry: dict[str, FormatCapability] = {}
    for fmt_id, scan_ok, clean_ok, pres, c2pa_s, limits, eng_name, healthy in specs:
        display_name, category, mime_type, exts = FORMAT_META[fmt_id]
        registry[fmt_id] = FormatCapability(
            format_id=fmt_id,
            display_name=display_name,
            category=category,
            mime_type=mime_type,
            extensions=exts,
            scan_available=scan_ok,
            clean_available=clean_ok,
            preservation_notes=pres,
            c2pa_support=c2pa_s,
            known_limits=limits,
            engine_name=eng_name,
            engine_healthy=healthy,
            health_detail="Available" if healthy else "Missing required runtime engine",
        )
    return registry
