"""Image metadata engine for JPEG, PNG, and WebP.

Uses ExifTool with per-format safe policies (never blind Pillow `.save()`).
Uses Pillow strictly for decoding and before/after integrity verification.
"""

from __future__ import annotations

import shutil
import threading
from pathlib import Path

from PIL import Image, ImageChops

from metadata_cleaner.core.models import (
    CleaningPolicy,
    DetectionResult,
    IntegrityCheck,
    MetadataRecord,
)
from metadata_cleaner.engines.base import BaseEngine, CleanOutput, ScanOutput
from metadata_cleaner.engines.exiftool import ExifToolWrapper


class ImageEngine(BaseEngine):
    supported_formats = {"jpeg", "png", "webp"}
    name = "ImageEngine (ExifTool + Pillow)"

    def __init__(self, exiftool: ExifToolWrapper | None = None) -> None:
        self.exiftool = exiftool or ExifToolWrapper()

    def is_available(self) -> bool:
        return self.exiftool.is_available()

    def get_version(self) -> str:
        pil_ver = getattr(Image, "__version__", "unknown")
        return f"ExifTool {self.exiftool.get_version()} / Pillow {pil_ver}"

    def scan(
        self,
        input_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> ScanOutput:
        records, err = self.exiftool.scan_json(input_path, cancel_event=cancel_event)
        warnings: list[str] = []
        limitations = [
            "Does not remove visible watermarks, steganography, or pixel-level fingerprints."
        ]

        if err:
            return ScanOutput(
                records=[],
                warnings=[err],
                limitations=limitations,
                can_clean=False,
                block_reason=err,
                engine_name=self.name,
                engine_version=self.get_version(),
            )

        # Validate image readability with Pillow
        try:
            with Image.open(input_path) as img:
                img.verify()
        except Exception as exc:
            msg = f"Image failed structural decode validation: {exc}"
            return ScanOutput(
                records=records,
                warnings=[msg],
                limitations=limitations,
                can_clean=False,
                block_reason=msg,
                engine_name=self.name,
                engine_version=self.get_version(),
            )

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
        if fmt not in self.supported_formats:
            return CleanOutput(
                success=False,
                error_code="UNSUPPORTED_IMAGE_FORMAT",
                error_message=f"Format '{fmt}' is not enabled for Safe Clean in ImageEngine.",
            )

        # Copy input to staging first so original is never touched
        staged_output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(input_path, staged_output_path)

        # Build per-format ExifTool policy args
        if fmt == "jpeg":
            args = [
                "-overwrite_original",
                "-all=",
                "--icc_profile:all",
                "-tagsFromFile",
                "@",
                "-Orientation",
                "-ColorSpace",
                "-ExifVersion",
                "-InteropIndex",
            ]
            if not policy.remove_thumbnails:
                # Safe Clean removes EXIF thumbnail with -all= unless explicitly preserved;
                # JPEG main image is never re-encoded.
                pass
        elif fmt == "png":
            args = [
                "-overwrite_original",
                "-EXIF:all=",
                "-XMP:all=",
                "-PNG:Comment=",
                "-PNG:Author=",
                "-PNG:Title=",
                "-PNG:Description=",
                "-PNG:Copyright=",
                "-PNG:CreationTime=",
                "-PNG:Software=",
                "-PNG:Disclaimer=",
                "-PNG:Warning=",
                "-PNG:Source=",
                "-PNG:XML:com.adobe.xmp=",
                "-PNG:RawProfileTypeExif=",
                "-PNG:RawProfileTypeIptc=",
                "-PNG:RawProfileTypeXmp=",
                "-TextualData:all=",
            ]
        elif fmt == "webp":
            args = [
                "-overwrite_original",
                "-EXIF:all=",
                "-XMP:all=",
            ]
        else:
            return CleanOutput(
                success=False,
                error_code="UNSUPPORTED_IMAGE_FORMAT",
                error_message=f"No policy defined for {fmt}",
            )

        res = self.exiftool.run_command(
            args,
            staged_output_path,
            cancel_event=cancel_event,
        )
        if res.cancelled:
            return CleanOutput(success=False, cancelled=True, error_code="CANCELLED", error_message="Cancelled")
        if res.timed_out:
            return CleanOutput(success=False, error_code="EXIFTOOL_TIMEOUT", error_message="ExifTool timed out.")
        if res.returncode != 0:
            stderr_txt = res.stderr.decode("utf-8", errors="replace").strip()
            return CleanOutput(
                success=False,
                error_code="EXIFTOOL_CLEAN_FAILED",
                error_message=f"ExifTool failed (code {res.returncode}): {stderr_txt}",
            )

        return CleanOutput(
            success=True,
            output_path=staged_output_path,
            limitations=[
                "Pixel data preserved without re-encoding; visual watermarks or non-metadata payloads are not altered."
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

        # 1. Re-scan with ExifTool
        after_records, err = self.exiftool.scan_json(staged_output_path, cancel_event=cancel_event)
        if err:
            checks.append(IntegrityCheck("ExifTool rescan", False, err))
            return checks, [], [err]
        checks.append(IntegrityCheck("ExifTool rescan", True, f"Rescanned ({len(after_records)} tags visible)."))

        # 2. Decode & compare via Pillow
        try:
            with Image.open(input_path) as src_img, Image.open(staged_output_path) as out_img:
                src_img.load()
                out_img.load()

                dim_ok = src_img.size == out_img.size
                checks.append(
                    IntegrityCheck(
                        "Dimensions preserved",
                        dim_ok,
                        f"Before {src_img.size}, After {out_img.size}",
                    )
                )

                mode_ok = src_img.mode == out_img.mode
                checks.append(
                    IntegrityCheck(
                        "Color mode preserved",
                        mode_ok,
                        f"Before {src_img.mode}, After {out_img.mode}",
                    )
                )

                src_frames = getattr(src_img, "n_frames", 1)
                out_frames = getattr(out_img, "n_frames", 1)
                frames_ok = src_frames == out_frames
                checks.append(
                    IntegrityCheck(
                        "Frame count preserved",
                        frames_ok,
                        f"Before {src_frames}, After {out_frames}",
                    )
                )

                src_icc = src_img.info.get("icc_profile")
                out_icc = out_img.info.get("icc_profile")
                if src_icc:
                    icc_ok = src_icc == out_icc
                    checks.append(
                        IntegrityCheck(
                            "ICC color profile preserved",
                            icc_ok,
                            f"ICC bytes: {len(src_icc)} -> {len(out_icc) if out_icc else 0}",
                        )
                    )

                # Pixel-level equality check (exact for lossless formats & untouched JPEG DCT decode)
                if dim_ok and mode_ok and src_frames == 1:
                    diff_img = ImageChops.difference(src_img, out_img)
                    bbox = diff_img.getbbox()
                    pixel_equal = bbox is None
                    checks.append(
                        IntegrityCheck(
                            "Decoded pixel equality",
                            pixel_equal,
                            "Identical decoded pixel values (0 pixel delta)."
                            if pixel_equal
                            else f"Decoded pixels differed in region {bbox}.",
                        )
                    )
        except Exception as exc:
            checks.append(IntegrityCheck("Pillow decode verification", False, f"Decode error: {exc}"))
            warnings.append(f"Image verification decode error: {exc}")

        return checks, after_records, warnings
