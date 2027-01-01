"""Background Qt workers for non-blocking scanning and conservative-concurrency cleaning."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from metadata_cleaner.core.models import (
    AppSettings,
    CleaningPolicy,
    FileResult,
    OutputConfig,
)
from metadata_cleaner.core.pipeline import MetadataPipeline
from metadata_cleaner.core.policies import output_config_from_settings


class ScanWorker(QObject):
    item_scanned = Signal(int, object)  # row, FileResult
    progress_changed = Signal(int, int)  # completed, total
    finished = Signal()

    def __init__(
        self,
        pipeline: MetadataPipeline,
        jobs: list[tuple[int, Path]],
        policy: CleaningPolicy,
    ) -> None:
        super().__init__()
        self.pipeline = pipeline
        self.jobs = jobs
        self.policy = policy
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        total = len(self.jobs)
        completed = 0
        for row, path in self.jobs:
            if self.cancel_event.is_set():
                break
            res = self.pipeline.scan_file(path, self.policy, cancel_event=self.cancel_event)
            self.item_scanned.emit(row, res)
            completed += 1
            self.progress_changed.emit(completed, total)
        self.finished.emit()


class CleanWorker(QObject):
    item_progress = Signal(int, int)  # row, percent
    item_finished = Signal(int, object)  # row, FileResult
    batch_progress = Signal(int, int)  # completed, total
    finished = Signal()

    def __init__(
        self,
        pipeline: MetadataPipeline,
        settings: AppSettings,
        jobs: list[tuple[int, Path, Path | None, FileResult]],
        policy: CleaningPolicy,
    ) -> None:
        super().__init__()
        self.pipeline = pipeline
        self.settings = settings
        self.jobs = jobs
        self.policy = policy
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        total = len(self.jobs)
        completed = 0
        large_threshold = self.settings.large_file_threshold_mib * 1024 * 1024

        small_jobs = [j for j in self.jobs if j[3].input_size < large_threshold]
        large_jobs = [j for j in self.jobs if j[3].input_size >= large_threshold]

        def _process_one(job: tuple[int, Path, Path | None, FileResult]) -> tuple[int, FileResult]:
            row, path, input_root, pre_res = job
            out_cfg: OutputConfig = output_config_from_settings(self.settings, input_root=input_root)
            res = self.pipeline.clean_file(
                path,
                self.policy,
                out_cfg,
                pre_scanned=pre_res,
                cancel_event=self.cancel_event,
                progress_cb=lambda pct, r=row: self.item_progress.emit(r, pct),
            )
            return row, res

        # 1. Conservative parallel execution for small files (max 2 workers)
        if small_jobs and not self.cancel_event.is_set():
            max_workers = max(1, min(2, self.settings.max_concurrent_small_jobs))
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                future_map = {pool.submit(_process_one, j): j[0] for j in small_jobs}
                for fut in as_completed(future_map):
                    row, res = fut.result()
                    self.item_finished.emit(row, res)
                    completed += 1
                    self.batch_progress.emit(completed, total)

        # 2. Strictly sequential (1 at a time) for large files (video/multi-hundred-MB)
        for job in large_jobs:
            if self.cancel_event.is_set():
                break
            row, res = _process_one(job)
            self.item_finished.emit(row, res)
            completed += 1
            self.batch_progress.emit(completed, total)

        self.finished.emit()
