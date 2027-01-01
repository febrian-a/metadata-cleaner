"""ExifTool subprocess wrapper for structured JSON scanning and targeted cleaning."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from metadata_cleaner.core.models import MetadataDisposition, MetadataRecord
from metadata_cleaner.utils.resources import find_bundled_tool
from metadata_cleaner.utils.subprocesses import SubprocessResult, run_safe_subprocess

# Technical/structural groups and tag suffixes that are NOT personal descriptive metadata
IGNORED_SYSTEM_GROUPS = {"System", "ExifTool", "File", "Composite"}

RETAINED_TECHNICAL_GROUPS = {"ICC_Profile", "JFIF", "PNG-pHYs", "PNG-sRGB", "PNG-gAMA", "PNG-cHRM", "RIFF"}

RETAINED_TECHNICAL_TAGS = {
    "Orientation",
    "XResolution",
    "YResolution",
    "ResolutionUnit",
    "YCbCrPositioning",
    "ColorSpace",
    "ExifVersion",
    "InteropIndex",
    "ImageWidth",
    "ImageHeight",
    "BitDepth",
    "ColorType",
    "Compression",
    "Filter",
    "Interlace",
    "SRGBRendering",
    "Gamma",
    "PixelsPerUnitX",
    "PixelsPerUnitY",
    "PixelUnits",
    "ProfileDescription",
    "ProfileCMMType",
    "ColorSpaceData",
    "ProfileConnectionSpace",
    "VP8Version",
    "WebPFlags",
    "Alpha",
    "Animation",
    "FrameCount",
    "Duration",
}

REMOVABLE_GROUPS = {
    "EXIF",
    "IFD0",
    "IFD1",
    "ExifIFD",
    "GPS",
    "InteropIFD",
    "MakerNotes",
    "XMP",
    "XMP-dc",
    "XMP-xmp",
    "XMP-xmpMM",
    "XMP-photoshop",
    "XMP-tiff",
    "XMP-exif",
    "XMP-pdf",
    "XMP-iptcCore",
    "XMP-iptcExt",
    "XMP-plus",
    "IPTC",
    "Comment",
    "PNG",
    "PNG-tEXt",
    "PNG-iTXt",
    "PNG-zTXt",
    "PDF",
    "QuickTime",
    "Matroska",
    "ID3",
    "Vorbis",
    "FLAC",
}


class ExifToolWrapper:
    def __init__(self) -> None:
        self._version_cache: str | None = None

    @property
    def exe_path(self) -> Path | None:
        return find_bundled_tool("exiftool")

    def is_available(self) -> bool:
        return self.exe_path is not None

    def get_version(self) -> str:
        if self._version_cache is not None:
            return self._version_cache
        exe = self.exe_path
        if not exe:
            return "unavailable"
        res = run_safe_subprocess([str(exe), "-ver"], timeout_seconds=10.0)
        if res.returncode == 0:
            self._version_cache = res.stdout.decode("utf-8", errors="replace").strip()
            return self._version_cache
        return "unknown"

    def scan_json(
        self,
        path: Path,
        cancel_event: threading.Event | None = None,
    ) -> tuple[list[MetadataRecord], str]:
        """Run ExifTool JSON scan and classify records into Removable vs Retained."""
        exe = self.exe_path
        if not exe:
            return [], "ExifTool binary not found."

        args = [
            str(exe),
            "-j",
            "-G1",
            "-s",
            "-a",
            "-u",
            "-api",
            "LargeFileSupport=1",
            "--",
            str(path),
        ]
        res = run_safe_subprocess(args, timeout_seconds=60.0, cancel_event=cancel_event)
        if res.cancelled:
            return [], "Cancelled"
        if res.timed_out:
            return [], "ExifTool scan timed out."
        if res.returncode != 0 and not res.stdout:
            err = res.stderr.decode("utf-8", errors="replace").strip()
            return [], f"ExifTool scan failed: {err}"

        try:
            payload = json.loads(res.stdout.decode("utf-8", errors="replace"))
        except ValueError as exc:
            return [], f"Failed to parse ExifTool JSON: {exc}"

        if not payload or not isinstance(payload, list):
            return [], ""

        raw_tags = payload[0]
        records: list[MetadataRecord] = []

        for full_key, raw_val in raw_tags.items():
            if full_key == "SourceFile":
                continue
            if ":" in full_key:
                group, tag = full_key.split(":", 1)
            else:
                group, tag = "General", full_key

            if group in IGNORED_SYSTEM_GROUPS:
                continue

            val_str = self._stringify_value(raw_val)
            normalized = f"{group.lower()}:{tag.lower()}"

            if group in RETAINED_TECHNICAL_GROUPS or tag in RETAINED_TECHNICAL_TAGS:
                disp = MetadataDisposition.RETAINED_REQUIRED
                reason = "Technical/color/layout property required for accurate rendering"
            elif group in REMOVABLE_GROUPS or group.startswith("XMP") or group.startswith("PNG"):
                disp = MetadataDisposition.REMOVABLE
                reason = "Descriptive or device metadata"
            else:
                disp = MetadataDisposition.REMOVABLE
                reason = "Container metadata tag"

            records.append(
                MetadataRecord(
                    key=full_key,
                    normalized_key=normalized,
                    group=group,
                    value=val_str,
                    scanner="exiftool",
                    disposition=disp,
                    reason=reason,
                )
            )

        return records, ""

    def run_command(
        self,
        extra_args: list[str],
        target_path: Path,
        cancel_event: threading.Event | None = None,
        timeout_seconds: float = 120.0,
    ) -> SubprocessResult:
        exe = self.exe_path
        if not exe:
            return SubprocessResult(returncode=-1, stdout=b"", stderr=b"ExifTool not found")

        args = [
            str(exe),
            "-api",
            "LargeFileSupport=1",
            *extra_args,
            "--",
            str(target_path),
        ]
        return run_safe_subprocess(
            args,
            timeout_seconds=timeout_seconds,
            cancel_event=cancel_event,
        )

    @staticmethod
    def _stringify_value(val: object) -> str:
        if isinstance(val, (list, dict)):
            text = json.dumps(val, ensure_ascii=False)
        else:
            text = str(val)
        if len(text) > 500:
            return text[:497] + "..."
        return text
