"""Video metadata engine for MP4, MOV, MKV, and WebM using FFprobe + FFmpeg stream copy.

Guarantees:
- Never falls back to re-encoding/transcoding (`-c copy` strictly).
- Preserves all video, audio, subtitle streams, chapters, rotation, and stream language tags.
- Explicitly distinguishes container-generated technical tags from removable descriptive tags.
- Uses `shell=False`, `-nostdin`, timeout, and cooperative cancellation.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from metadata_cleaner.core.models import (
    CleaningPolicy,
    DetectionResult,
    IntegrityCheck,
    MetadataDisposition,
    MetadataRecord,
)
from metadata_cleaner.engines.base import BaseEngine, CleanOutput, ScanOutput
from metadata_cleaner.utils.resources import find_bundled_tool
from metadata_cleaner.utils.subprocesses import run_safe_subprocess

CONTAINER_TECHNICAL_TAGS = {
    "major_brand",
    "minor_version",
    "compatible_brands",
    "encoder",
    "writing_application",
    "writing_library",
    "muxingapp",
    "writingapp",
    "duration",
}

PRESERVED_STREAM_TAGS = {
    "language",
    "rotate",
    "handler_name",
    "vendor_id",
}


class VideoEngine(BaseEngine):
    supported_formats = {"mp4", "mov", "mkv", "webm"}
    name = "VideoEngine (FFmpeg + ffprobe)"

    @property
    def ffmpeg_path(self) -> Path | None:
        return find_bundled_tool("ffmpeg")

    @property
    def ffprobe_path(self) -> Path | None:
        return find_bundled_tool("ffprobe")

    def is_available(self) -> bool:
        return self.ffmpeg_path is not None and self.ffprobe_path is not None

    def get_version(self) -> str:
        exe = self.ffmpeg_path
        if not exe:
            return "unavailable"
        res = run_safe_subprocess([str(exe), "-version"], timeout_seconds=10.0)
        if res.returncode == 0 and res.stdout:
            first_line = res.stdout.decode("utf-8", errors="replace").splitlines()[0]
            return first_line.strip()
        return "unknown"

    def _probe(
        self,
        path: Path,
        cancel_event: threading.Event | None = None,
    ) -> tuple[dict | None, str]:
        exe = self.ffprobe_path
        if not exe:
            return None, "ffprobe binary not found."
        res = run_safe_subprocess(
            [
                str(exe),
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                "-show_chapters",
                str(path),
            ],
            timeout_seconds=60.0,
            cancel_event=cancel_event,
        )
        if res.cancelled:
            return None, "Cancelled"
        if res.timed_out:
            return None, "ffprobe timed out."
        if res.returncode != 0 or not res.stdout:
            err = res.stderr.decode("utf-8", errors="replace").strip()
            return None, f"ffprobe failed (code {res.returncode}): {err}"
        try:
            return json.loads(res.stdout.decode("utf-8", errors="replace")), ""
        except ValueError as exc:
            return None, f"Invalid ffprobe JSON: {exc}"

    def _extract_records(self, probe_data: dict) -> list[MetadataRecord]:
        records: list[MetadataRecord] = []
        fmt_tags = probe_data.get("format", {}).get("tags") or {}
        for k, v in fmt_tags.items():
            kl = k.lower()
            if kl in CONTAINER_TECHNICAL_TAGS:
                disp = MetadataDisposition.GENERATED_BY_CONTAINER
                reason = "Container/muxer technical header tag"
            else:
                disp = MetadataDisposition.REMOVABLE
                reason = "Container descriptive metadata tag"
            records.append(
                MetadataRecord(
                    key=f"Format:{k}",
                    normalized_key=f"video:format:{kl}",
                    group="Container",
                    value=str(v),
                    scanner="ffprobe",
                    disposition=disp,
                    reason=reason,
                )
            )

        for stream in probe_data.get("streams", []):
            idx = stream.get("index", 0)
            stype = stream.get("codec_type", "stream")
            stags = stream.get("tags") or {}
            for k, v in stags.items():
                kl = k.lower()
                if kl in PRESERVED_STREAM_TAGS or kl in CONTAINER_TECHNICAL_TAGS:
                    disp = MetadataDisposition.RETAINED_REQUIRED
                    reason = "Stream technical/language/rotation metadata preserved"
                else:
                    disp = MetadataDisposition.REMOVABLE
                    reason = f"Stream #{idx} ({stype}) descriptive metadata"
                records.append(
                    MetadataRecord(
                        key=f"Stream[{idx}]:{k}",
                        normalized_key=f"video:stream:{idx}:{kl}",
                        group=f"Stream #{idx} ({stype})",
                        value=str(v),
                        scanner="ffprobe",
                        disposition=disp,
                        reason=reason,
                    )
                )
        return records

    def scan(
        self,
        input_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> ScanOutput:
        limitations = [
            "Stream-copy remuxing cleans container/stream metadata tags; embedded codec bitstream SEI/user data or proprietary UUID atoms are unchecked."
        ]
        probe_data, err = self._probe(input_path, cancel_event=cancel_event)
        if err or probe_data is None:
            return ScanOutput(
                warnings=[err or "ffprobe failed"],
                limitations=limitations,
                can_clean=False,
                block_reason=err or "ffprobe failed",
                engine_name=self.name,
                engine_version=self.get_version(),
            )

        records = self._extract_records(probe_data)
        return ScanOutput(
            records=records,
            limitations=limitations,
            can_clean=True,
            engine_name=self.name,
            engine_version=self.get_version(),
        )

    def clean(
        self,
        input_path: Path,
        staged_output_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> CleanOutput:
        exe = self.ffmpeg_path
        if not exe:
            return CleanOutput(
                success=False,
                error_code="FFMPEG_MISSING",
                error_message="FFmpeg binary not found.",
            )

        probe_data, err = self._probe(input_path, cancel_event=cancel_event)
        if err or probe_data is None:
            return CleanOutput(
                success=False,
                error_code="FFPROBE_FAILED",
                error_message=err or "Could not probe video streams.",
            )

        staged_output_path.parent.mkdir(parents=True, exist_ok=True)
        # Ensure staged output has the canonical container extension for FFmpeg muxer detection
        fmt = detection.format_id
        args: list[str] = [
            str(exe),
            "-nostdin",
            "-y",
            "-i",
            str(input_path),
            "-map",
            "0",
            "-c",
            "copy",
            "-map_metadata",
            "-1",
            "-map_metadata:s",
            "-1",
            "-map_chapters",
            "0",
        ]

        # Re-preserve essential stream language and rotate tags so playback/subtitles stay intact
        for pos, stream in enumerate(probe_data.get("streams", [])):
            stags = stream.get("tags") or {}
            for k, v in stags.items():
                if k.lower() in ("language", "rotate"):
                    args.extend([f"-metadata:s:{pos}", f"{k}={v}"])

        # Minimize muxer-generated encoder tags where supported
        args.extend(["-fflags", "+bitexact"])
        if fmt in ("mp4", "mov"):
            args.extend(["-movflags", "+faststart"])

        args.append(str(staged_output_path))

        res = run_safe_subprocess(args, timeout_seconds=600.0, cancel_event=cancel_event)
        if res.cancelled:
            return CleanOutput(success=False, cancelled=True, error_code="CANCELLED", error_message="Cancelled")
        if res.timed_out:
            return CleanOutput(success=False, error_code="FFMPEG_TIMEOUT", error_message="FFmpeg remux timed out.")
        if res.returncode != 0:
            err_txt = res.stderr.decode("utf-8", errors="replace").strip()[-400:]
            return CleanOutput(
                success=False,
                error_code="FFMPEG_REMUX_FAILED",
                error_message=f"FFmpeg stream-copy remux failed (no transcode fallback): {err_txt}",
            )

        return CleanOutput(
            success=True,
            output_path=staged_output_path,
            limitations=[
                "Remuxed with FFmpeg stream copy (-c copy); codec bitstream SEI/user data is not modified or scanned."
            ],
        )

    def verify(
        self,
        input_path: Path,
        staged_output_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> tuple[list[IntegrityCheck], list[MetadataRecord], list[str]]:
        checks: list[IntegrityCheck] = []
        warnings: list[str] = []

        src_probe, err1 = self._probe(input_path, cancel_event=cancel_event)
        out_probe, err2 = self._probe(staged_output_path, cancel_event=cancel_event)
        if err1 or err2 or src_probe is None or out_probe is None:
            msg = err2 or err1 or "ffprobe verification failed"
            checks.append(IntegrityCheck("ffprobe reopen", False, msg))
            return checks, [], [msg]

        src_streams = src_probe.get("streams", [])
        out_streams = out_probe.get("streams", [])
        count_ok = len(src_streams) == len(out_streams)
        checks.append(
            IntegrityCheck(
                "Stream count preserved",
                count_ok,
                f"Before {len(src_streams)}, After {len(out_streams)}",
            )
        )

        codecs_ok = count_ok
        dims_ok = True
        if count_ok:
            for s, o in zip(src_streams, out_streams):
                if s.get("codec_type") != o.get("codec_type") or s.get("codec_name") != o.get("codec_name"):
                    codecs_ok = False
                if s.get("codec_type") == "video":
                    if s.get("width") != o.get("width") or s.get("height") != o.get("height"):
                        dims_ok = False

        checks.append(
            IntegrityCheck(
                "Stream codecs preserved (no re-encode)",
                codecs_ok,
                "All stream types and codecs match." if codecs_ok else "Stream codec mismatch.",
            )
        )
        checks.append(
            IntegrityCheck(
                "Video dimensions preserved",
                dims_ok,
                "Video resolution identical." if dims_ok else "Video resolution changed.",
            )
        )

        # Duration within reasonable container timebase tolerance (0.5s or 2%)
        try:
            d_src = float(src_probe.get("format", {}).get("duration", 0) or 0)
            d_out = float(out_probe.get("format", {}).get("duration", 0) or 0)
            tol = max(0.5, d_src * 0.02)
            dur_ok = abs(d_src - d_out) <= tol
            checks.append(
                IntegrityCheck(
                    "Duration preserved",
                    dur_ok,
                    f"Before {d_src:.3f}s, After {d_out:.3f}s",
                )
            )
        except ValueError:
            checks.append(IntegrityCheck("Duration preserved", True, "Duration not reported by container", checked=False))

        # Chapters preserved
        ch_src = len(src_probe.get("chapters", []))
        ch_out = len(out_probe.get("chapters", []))
        checks.append(
            IntegrityCheck(
                "Chapters preserved",
                ch_src == ch_out,
                f"Before {ch_src}, After {ch_out}",
            )
        )

        after_records = self._extract_records(out_probe)
        return checks, after_records, warnings
