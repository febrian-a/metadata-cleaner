"""Audio metadata engine for MP3, FLAC, WAV, and M4A using Mutagen (no re-encoding).

Guarantees:
- Audio frames/PCM payload are never re-encoded.
- Preserves cover art, ReplayGain, and lyrics by default (removable only via opt-in policy).
- Verifies sample rate, channel count, duration, and removal of descriptive tags.
"""

from __future__ import annotations

import shutil
import threading
from pathlib import Path

import mutagen
from mutagen.flac import FLAC
from mutagen.id3 import ID3
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from mutagen.wave import WAVE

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

REPLAYGAIN_PREFIXES = ("replaygain_", "r128_")
LYRICS_KEYS = {"uslt", "sylt", "lyrics", "\xa9lyr"}
COVER_KEYS = {"apic", "covr"}


class AudioEngine(BaseEngine):
    supported_formats = {"mp3", "flac", "wav", "m4a"}
    name = "AudioEngine (Mutagen)"

    def is_available(self) -> bool:
        return mutagen is not None

    def get_version(self) -> str:
        return f"mutagen {mutagen.version_string}"

    def _open_audio(self, path: Path, fmt: str):
        if fmt == "mp3":
            return MP3(path)
        if fmt == "flac":
            return FLAC(path)
        if fmt == "m4a":
            return MP4(path)
        if fmt == "wav":
            return WAVE(path)
        return mutagen.File(path)

    def _classify_key(self, key: str, policy: CleaningPolicy) -> tuple[MetadataDisposition, str]:
        kl = key.lower()
        base_id = kl.split(":")[0]
        if base_id in COVER_KEYS or kl.startswith("apic"):
            if policy.mode == "advanced" and policy.remove_cover_art:
                return MetadataDisposition.REMOVABLE, "Cover art (opt-in removal in Advanced mode)"
            return MetadataDisposition.RETAINED_REQUIRED, "Cover art preserved by default"
        if any(kl.startswith(p) for p in REPLAYGAIN_PREFIXES) or "replaygain" in kl:
            return MetadataDisposition.RETAINED_REQUIRED, "ReplayGain playback loudness tag preserved"
        if base_id in LYRICS_KEYS or "lyrics" in kl:
            return MetadataDisposition.RETAINED_REQUIRED, "Lyrics preserved by default"
        return MetadataDisposition.REMOVABLE, "Descriptive audio tag"

    def scan(
        self,
        input_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> ScanOutput:
        fmt = detection.format_id
        records: list[MetadataRecord] = []
        warnings: list[str] = []
        limitations = ["Audio stream frames are never re-encoded."]

        try:
            audio = self._open_audio(input_path, fmt)
        except Exception as exc:
            msg = f"Failed to parse audio file: {exc}"
            return ScanOutput(
                warnings=[msg],
                limitations=limitations,
                can_clean=False,
                block_reason=msg,
                engine_name=self.name,
                engine_version=self.get_version(),
            )

        if audio is None:
            return ScanOutput(
                warnings=["Unrecognized audio container."],
                limitations=limitations,
                can_clean=False,
                block_reason="Unrecognized audio container.",
                engine_name=self.name,
                engine_version=self.get_version(),
            )

        if audio.tags:
            for key in list(audio.tags.keys()):
                val = audio.tags[key]
                val_str = self._format_tag_value(key, val)
                disp, reason = self._classify_key(str(key), policy)
                records.append(
                    MetadataRecord(
                        key=f"Audio:{key}",
                        normalized_key=f"audio:{fmt}:{str(key).lower()}",
                        group=f"{fmt.upper()} Tags",
                        value=val_str,
                        scanner="mutagen",
                        disposition=disp,
                        reason=reason,
                    )
                )

        # FLAC embedded pictures are stored outside Vorbis comments
        if fmt == "flac" and isinstance(audio, FLAC) and audio.pictures:
            disp = (
                MetadataDisposition.REMOVABLE
                if (policy.mode == "advanced" and policy.remove_cover_art)
                else MetadataDisposition.RETAINED_REQUIRED
            )
            records.append(
                MetadataRecord(
                    key="FLAC:Pictures",
                    normalized_key="audio:flac:pictures",
                    group="FLAC Pictures",
                    value=f"{len(audio.pictures)} embedded picture block(s)",
                    scanner="mutagen",
                    disposition=disp,
                    reason="Cover art preserved by default"
                    if disp != MetadataDisposition.REMOVABLE
                    else "Cover art scheduled for removal (Advanced opt-in)",
                )
            )

        # WAV may also contain RIFF INFO chunks not parsed by Mutagen ID3; cross-check via ffprobe if available
        if fmt == "wav":
            ffprobe = find_bundled_tool("ffprobe")
            if ffprobe:
                res = run_safe_subprocess(
                    [str(ffprobe), "-v", "quiet", "-print_format", "json", "-show_format", str(input_path)],
                    timeout_seconds=15.0,
                    cancel_event=cancel_event,
                )
                if res.returncode == 0 and res.stdout:
                    import json

                    try:
                        info = json.loads(res.stdout.decode("utf-8", errors="replace"))
                        for k, v in (info.get("format", {}).get("tags") or {}).items():
                            nk = f"audio:wav:riff:{k.lower()}"
                            records.append(
                                MetadataRecord(
                                    key=f"RIFF-INFO:{k}",
                                    normalized_key=nk,
                                    group="WAV RIFF INFO",
                                    value=str(v),
                                    scanner="ffprobe",
                                    disposition=MetadataDisposition.REMOVABLE,
                                    reason="RIFF INFO metadata chunk",
                                )
                            )
                    except ValueError:
                        pass

        return ScanOutput(
            records=records,
            warnings=warnings,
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
        fmt = detection.format_id
        staged_output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(input_path, staged_output_path)

        try:
            # For WAV with RIFF INFO chunks, FFmpeg stream copy cleanly strips RIFF INFO without re-encoding PCM
            if fmt == "wav":
                ffmpeg = find_bundled_tool("ffmpeg")
                if ffmpeg:
                    tmp_wav = staged_output_path.with_name(staged_output_path.stem + "_tmp.wav")
                    res = run_safe_subprocess(
                        [
                            str(ffmpeg),
                            "-nostdin",
                            "-y",
                            "-i",
                            str(staged_output_path),
                            "-map",
                            "0:a",
                            "-c:a",
                            "copy",
                            "-map_metadata",
                            "-1",
                            "-fflags",
                            "+bitexact",
                            str(tmp_wav),
                        ],
                        timeout_seconds=120.0,
                        cancel_event=cancel_event,
                    )
                    if res.returncode == 0 and tmp_wav.is_file():
                        tmp_wav.replace(staged_output_path)
                    else:
                        tmp_wav.unlink(missing_ok=True)

            audio = self._open_audio(staged_output_path, fmt)
            if audio is None:
                return CleanOutput(
                    success=False,
                    error_code="AUDIO_OPEN_FAILED",
                    error_message="Could not open staged audio file.",
                )

            if audio.tags:
                keys_to_delete: list[str] = []
                for key in list(audio.tags.keys()):
                    disp, _ = self._classify_key(str(key), policy)
                    if disp == MetadataDisposition.REMOVABLE:
                        keys_to_delete.append(key)
                for key in keys_to_delete:
                    del audio.tags[key]

                # For MP3, if no tags remain at all, strip ID3v1/v2 cleanly
                if fmt == "mp3" and len(audio.tags.keys()) == 0:
                    audio.delete()
                else:
                    audio.save()

            if fmt == "flac" and isinstance(audio, FLAC):
                if policy.mode == "advanced" and policy.remove_cover_art:
                    audio.clear_pictures()
                    audio.save()

        except Exception as exc:
            return CleanOutput(
                success=False,
                error_code="AUDIO_CLEAN_FAILED",
                error_message=f"Audio tag cleaning failed: {exc}",
            )

        return CleanOutput(
            success=True,
            output_path=staged_output_path,
            limitations=["Audio frames preserved without re-encoding."],
        )

    def verify(
        self,
        input_path: Path,
        staged_output_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> tuple[list[IntegrityCheck], list[MetadataRecord], list[str]]:
        fmt = detection.format_id
        checks: list[IntegrityCheck] = []
        warnings: list[str] = []

        try:
            src = self._open_audio(input_path, fmt)
            out = self._open_audio(staged_output_path, fmt)
            if src is None or out is None:
                checks.append(IntegrityCheck("Audio reopen", False, "Failed to reopen audio file."))
                return checks, [], ["Audio reopen failed."]

            sr_ok = getattr(src.info, "sample_rate", None) == getattr(out.info, "sample_rate", None)
            ch_ok = getattr(src.info, "channels", None) == getattr(out.info, "channels", None)
            dur_src = float(getattr(src.info, "length", 0.0) or 0.0)
            dur_out = float(getattr(out.info, "length", 0.0) or 0.0)
            dur_ok = abs(dur_src - dur_out) <= max(0.25, dur_src * 0.02)

            checks.append(
                IntegrityCheck(
                    "Sample rate & channels preserved",
                    sr_ok and ch_ok,
                    f"Before {getattr(src.info, 'sample_rate', '?')}Hz/{getattr(src.info, 'channels', '?')}ch, "
                    f"After {getattr(out.info, 'sample_rate', '?')}Hz/{getattr(out.info, 'channels', '?')}ch",
                )
            )
            checks.append(
                IntegrityCheck(
                    "Audio duration preserved",
                    dur_ok,
                    f"Before {dur_src:.3f}s, After {dur_out:.3f}s",
                )
            )
        except Exception as exc:
            checks.append(IntegrityCheck("Audio integrity check", False, str(exc)))
            return checks, [], [str(exc)]

        rescan = self.scan(staged_output_path, detection, policy, cancel_event=cancel_event)
        return checks, rescan.records, warnings

    @staticmethod
    def _format_tag_value(key: str, val: object) -> str:
        kl = str(key).lower()
        if kl.startswith("apic") or kl == "covr":
            return "<embedded cover art>"
        text = str(val)
        if len(text) > 300:
            return text[:297] + "..."
        return text
