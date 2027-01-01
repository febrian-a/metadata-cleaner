"""Core processing pipeline: Detect -> Scan -> Clean -> Verify -> Atomic Commit.

Completely independent of Qt/GUI so it can be reused by CLI, tests, or future APIs.
"""

from __future__ import annotations

import shutil
import threading
import time
from pathlib import Path
from typing import Callable

from metadata_cleaner.core.capabilities import build_capability_registry
from metadata_cleaner.core.detection import detect_format
from metadata_cleaner.core.models import (
    AppSettings,
    C2PAStatus,
    CleaningPolicy,
    FileResult,
    FileStatus,
    MetadataDisposition,
    OutputConfig,
)
from metadata_cleaner.core.paths import (
    check_disk_space,
    cleanup_staging_dir,
    commit_staged_file,
    create_job_staging_dir,
    resolve_output_path,
)
from metadata_cleaner.core.verification import compute_file_sha256, compute_metadata_diff
from metadata_cleaner.engines.audio import AudioEngine
from metadata_cleaner.engines.base import BaseEngine
from metadata_cleaner.engines.c2pa import C2PAEngine
from metadata_cleaner.engines.exiftool import ExifToolWrapper
from metadata_cleaner.engines.image import ImageEngine
from metadata_cleaner.engines.ooxml import OOXMLEngine
from metadata_cleaner.engines.pdf import PDFEngine
from metadata_cleaner.engines.video import VideoEngine
from metadata_cleaner.utils.logging import get_logger

ProgressCallback = Callable[[int], None]


class MetadataPipeline:
    def __init__(self, settings: AppSettings | None = None) -> None:
        self.settings = settings or AppSettings()
        self.logger = get_logger("metadata_cleaner.pipeline")
        self.exiftool = ExifToolWrapper()
        self.c2pa = C2PAEngine()
        self._engines: list[BaseEngine] = [
            ImageEngine(self.exiftool),
            OOXMLEngine(),
            PDFEngine(),
            VideoEngine(),
            AudioEngine(),
        ]
        self._format_engine_map: dict[str, BaseEngine] = {}
        for eng in self._engines:
            for fmt in eng.supported_formats:
                self._format_engine_map[fmt] = eng

    def get_engine_for_format(self, format_id: str) -> BaseEngine | None:
        return self._format_engine_map.get(format_id)

    def get_capabilities(self):
        return build_capability_registry()

    def scan_file(
        self,
        input_path: Path,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> FileResult:
        start = time.monotonic()
        result = FileResult(input_path=input_path, status=FileStatus.SCANNING)

        try:
            result.input_size = input_path.stat().st_size
        except OSError as exc:
            result.status = FileStatus.FAILED
            result.error_code = "FILE_UNREADABLE"
            result.error_message = f"Cannot access file: {exc}"
            return result

        max_bytes = int(self.settings.max_file_size_gib * 1024 * 1024 * 1024)
        if result.input_size > max_bytes:
            result.status = FileStatus.UNSUPPORTED
            result.error_code = "FILE_TOO_LARGE"
            result.error_message = (
                f"File size ({result.input_size / (1024**3):.2f} GiB) exceeds configured "
                f"limit ({self.settings.max_file_size_gib:.1f} GiB)."
            )
            return result

        detection = detect_format(input_path)
        result.detection = detection
        result.warnings.extend(detection.warnings)

        # C2PA offline check (non-blocking; reports Unsupported cleanly if c2patool absent)
        result.c2pa = self.c2pa.inspect(input_path, detection.format_id, cancel_event=cancel_event)
        if result.c2pa.status == C2PAStatus.DETECTED and not policy.remove_c2pa:
            result.warnings.append(
                "C2PA Content Credentials detected. Standard cleaning may invalidate provenance; "
                "default policy blocks modification unless explicitly opted in."
            )

        if not detection.is_supported:
            result.status = FileStatus.UNSUPPORTED
            result.elapsed_ms = int((time.monotonic() - start) * 1000)
            return result

        engine = self.get_engine_for_format(detection.format_id)
        if engine is None or not engine.is_available():
            result.status = FileStatus.UNSUPPORTED
            result.error_code = "ENGINE_UNAVAILABLE"
            result.error_message = (
                f"Required engine for {detection.display_name} is not available in this bundle."
            )
            result.elapsed_ms = int((time.monotonic() - start) * 1000)
            return result

        scan_out = engine.scan(input_path, detection, policy, cancel_event=cancel_event)
        result.engine_name = scan_out.engine_name or engine.name
        result.engine_version = scan_out.engine_version or engine.get_version()
        result.before_metadata = scan_out.records
        result.warnings.extend(scan_out.warnings)
        result.limitations.extend(scan_out.limitations)

        if cancel_event and cancel_event.is_set():
            result.status = FileStatus.CANCELLED
        elif not scan_out.can_clean:
            result.status = FileStatus.UNSUPPORTED
            result.error_message = scan_out.block_reason
        elif result.c2pa.status == C2PAStatus.DETECTED and not policy.remove_c2pa:
            result.status = FileStatus.UNSUPPORTED
            result.error_code = "C2PA_PROTECTED"
            result.error_message = "C2PA manifest present; opt-in removal required to modify."
        else:
            result.status = FileStatus.READY

        result.elapsed_ms = int((time.monotonic() - start) * 1000)
        self.logger.info(
            "Scanned format=%s status=%s tags=%d ms=%d",
            detection.format_id,
            result.status.value,
            len(result.before_metadata),
            result.elapsed_ms,
        )
        return result

    def clean_file(
        self,
        input_path: Path,
        policy: CleaningPolicy,
        output_config: OutputConfig,
        *,
        pre_scanned: FileResult | None = None,
        cancel_event: threading.Event | None = None,
        progress_cb: ProgressCallback | None = None,
    ) -> FileResult:
        start = time.monotonic()

        def _emit(pct: int) -> None:
            if progress_cb:
                progress_cb(pct)

        _emit(5)
        result = pre_scanned if (pre_scanned and pre_scanned.detection) else self.scan_file(input_path, policy, cancel_event)
        if result.status in (FileStatus.UNSUPPORTED, FileStatus.FAILED, FileStatus.CANCELLED):
            return result

        assert result.detection is not None
        detection = result.detection
        engine = self.get_engine_for_format(detection.format_id)
        if engine is None or not engine.is_available():
            result.status = FileStatus.UNSUPPORTED
            result.error_code = "ENGINE_UNAVAILABLE"
            result.error_message = f"Engine unavailable for {detection.display_name}."
            return result

        # Check if there is any removable metadata under current policy
        removable = [r for r in result.before_metadata if r.disposition == MetadataDisposition.REMOVABLE]
        if not removable:
            if policy.compute_sha256:
                result.sha256_input = compute_file_sha256(input_path)
            if policy.copy_when_no_removable:
                final_out = resolve_output_path(input_path, detection, output_config)
                final_out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(input_path, final_out)
                result.output_path = final_out
                result.output_size = final_out.stat().st_size
                if policy.compute_sha256:
                    result.sha256_output = compute_file_sha256(final_out)
            result.status = FileStatus.NO_REMOVABLE_METADATA
            result.after_metadata = list(result.before_metadata)
            result.diff = compute_metadata_diff(result.before_metadata, result.after_metadata)
            result.elapsed_ms = int((time.monotonic() - start) * 1000)
            _emit(100)
            return result

        result.status = FileStatus.CLEANING
        _emit(15)

        final_output = resolve_output_path(input_path, detection, output_config)
        ok_space, space_msg = check_disk_space(final_output.parent, result.input_size)
        if not ok_space:
            result.status = FileStatus.FAILED
            result.error_code = "INSUFFICIENT_DISK_SPACE"
            result.error_message = space_msg
            return result

        if policy.compute_sha256:
            result.sha256_input = compute_file_sha256(input_path)

        stage_dir: Path | None = None
        try:
            stage_dir = create_job_staging_dir()
            stage_ext = detection.canonical_ext or input_path.suffix
            staged_file = stage_dir / f"staged_output{stage_ext}"

            _emit(35)
            clean_out = engine.clean(
                input_path,
                staged_file,
                detection,
                policy,
                cancel_event=cancel_event,
            )
            result.warnings.extend(clean_out.warnings)
            result.limitations.extend(clean_out.limitations)

            if clean_out.cancelled or (cancel_event and cancel_event.is_set()):
                result.status = FileStatus.CANCELLED
                result.error_code = "CANCELLED"
                result.error_message = "Job cancelled by user."
                return result

            if not clean_out.success or not staged_file.is_file():
                result.status = FileStatus.FAILED
                result.error_code = clean_out.error_code or "CLEAN_FAILED"
                result.error_message = clean_out.error_message or "Cleaning failed."
                return result

            _emit(70)
            checks, after_records, verify_warnings = engine.verify(
                input_path,
                staged_file,
                detection,
                policy,
                cancel_event=cancel_event,
            )
            result.integrity_checks = checks
            result.after_metadata = after_records
            result.warnings.extend(verify_warnings)

            all_checks_passed = all(c.passed for c in checks if c.checked)
            if not all_checks_passed:
                result.status = FileStatus.FAILED
                result.error_code = "INTEGRITY_CHECK_FAILED"
                failed_names = [c.name for c in checks if c.checked and not c.passed]
                result.error_message = f"Integrity verification failed: {', '.join(failed_names)}. Output discarded."
                return result

            # Compute normalized before/after diff
            result.diff = compute_metadata_diff(
                result.before_metadata,
                result.after_metadata,
                unchecked_notes=result.limitations,
            )

            # Determine if any removable tags remain as residual
            residual_removable = [
                r for r in result.after_metadata if r.disposition == MetadataDisposition.REMOVABLE
            ]

            _emit(90)
            committed = commit_staged_file(staged_file, final_output, input_path)
            result.output_path = committed
            result.output_size = committed.stat().st_size
            if policy.compute_sha256:
                result.sha256_output = compute_file_sha256(committed)

            if residual_removable or clean_out.partial:
                result.status = FileStatus.PARTIAL
                if residual_removable:
                    result.warnings.append(
                        f"{len(residual_removable)} removable tag(s) remained after cleaning."
                    )
            else:
                result.status = FileStatus.CLEANED_VERIFIED

            _emit(100)
        except Exception as exc:
            result.status = FileStatus.FAILED
            result.error_code = "PIPELINE_EXCEPTION"
            result.error_message = str(exc)
        finally:
            cleanup_staging_dir(stage_dir)
            result.elapsed_ms = int((time.monotonic() - start) * 1000)

        self.logger.info(
            "Cleaned format=%s status=%s removed=%d remaining=%d ms=%d",
            detection.format_id,
            result.status.value,
            result.diff.removed_count,
            result.diff.remaining_count,
            result.elapsed_ms,
        )
        return result
