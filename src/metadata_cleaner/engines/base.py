"""Base engine interface for all metadata format handlers."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from metadata_cleaner.core.models import (
    CleaningPolicy,
    DetectionResult,
    IntegrityCheck,
    MetadataRecord,
)


@dataclass
class ScanOutput:
    records: list[MetadataRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    can_clean: bool = True
    block_reason: str = ""
    engine_name: str = ""
    engine_version: str = ""


@dataclass
class CleanOutput:
    success: bool
    output_path: Path | None = None
    warnings: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    error_code: str = ""
    error_message: str = ""
    partial: bool = False
    cancelled: bool = False


class BaseEngine(ABC):
    """Consistent interface for all format engines (no Qt dependencies)."""

    supported_formats: set[str] = set()
    name: str = "BaseEngine"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if all required runtime binaries/libraries for this engine exist."""

    @abstractmethod
    def get_version(self) -> str:
        """Return runtime version string of underlying library/tool."""

    @abstractmethod
    def scan(
        self,
        input_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> ScanOutput:
        """Inspect metadata without modifying the input file."""

    @abstractmethod
    def clean(
        self,
        input_path: Path,
        staged_output_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> CleanOutput:
        """Write a cleaned copy to staged_output_path without touching input_path."""

    @abstractmethod
    def verify(
        self,
        input_path: Path,
        staged_output_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> tuple[list[IntegrityCheck], list[MetadataRecord], list[str]]:
        """Re-scan staged output and run format-specific integrity checks.

        Returns (integrity_checks, after_metadata_records, extra_warnings).
        """
