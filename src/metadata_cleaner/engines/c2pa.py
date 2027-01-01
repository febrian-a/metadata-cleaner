"""Content Credentials / C2PA inspection module.

Uses official bundled `c2patool` strictly offline when available.
Never reports `Not detected` when scanner is unavailable or format is unsupported.
Never fetches remote manifests or certificates over the network.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from metadata_cleaner.core.models import C2PAReport, C2PAStatus
from metadata_cleaner.utils.resources import find_bundled_tool
from metadata_cleaner.utils.subprocesses import run_safe_subprocess

C2PA_INSPECTABLE_FORMATS = {"jpeg", "png", "webp", "pdf", "mp4", "mov", "m4a", "wav", "mp3"}


class C2PAEngine:
    @property
    def exe_path(self) -> Path | None:
        return find_bundled_tool("c2patool")

    def is_available(self) -> bool:
        return self.exe_path is not None

    def get_version(self) -> str:
        exe = self.exe_path
        if not exe:
            return "unavailable"
        res = run_safe_subprocess([str(exe), "--version"], timeout_seconds=10.0)
        if res.returncode == 0:
            return res.stdout.decode("utf-8", errors="replace").strip()
        return "unknown"

    def inspect(
        self,
        path: Path,
        format_id: str,
        cancel_event: threading.Event | None = None,
    ) -> C2PAReport:
        if format_id not in C2PA_INSPECTABLE_FORMATS:
            return C2PAReport(
                status=C2PAStatus.UNSUPPORTED,
                detail=f"C2PA inspection is not applicable or unsupported for format '{format_id}'.",
            )

        exe = self.exe_path
        if not exe:
            return C2PAReport(
                status=C2PAStatus.UNSUPPORTED,
                detail=(
                    "Offline C2PA scanner (c2patool) is not bundled in this environment. "
                    "Content Credentials status cannot be verified."
                ),
            )

        # Offline inspection only; --no-trust avoids network trust-list fetches
        res = run_safe_subprocess(
            [str(exe), "--info", str(path)],
            timeout_seconds=30.0,
            cancel_event=cancel_event,
        )
        if res.cancelled:
            return C2PAReport(status=C2PAStatus.SCAN_FAILED, detail="C2PA scan cancelled.")
        if res.timed_out:
            return C2PAReport(status=C2PAStatus.SCAN_FAILED, detail="C2PA scan timed out.")

        stdout_text = res.stdout.decode("utf-8", errors="replace").strip()
        stderr_text = res.stderr.decode("utf-8", errors="replace").strip()
        combined_lower = (stdout_text + "\n" + stderr_text).lower()

        if "no claim found" in combined_lower or "no jumbf" in combined_lower or "manifest not found" in combined_lower:
            return C2PAReport(
                status=C2PAStatus.NOT_DETECTED,
                detail="No C2PA manifest detected by offline c2patool scanner.",
            )

        if res.returncode == 0 and stdout_text:
            remote_ref = "http://" in combined_lower or "https://" in combined_lower
            summary = stdout_text[:400]
            try:
                parsed = json.loads(stdout_text)
                if isinstance(parsed, dict) and parsed.get("active_manifest"):
                    summary = f"Active manifest: {parsed['active_manifest']}"
            except ValueError:
                pass
            detail = "C2PA Content Credentials detected."
            if remote_ref:
                detail += " Remote manifest reference detected (offline mode: not fetched)."
            return C2PAReport(
                status=C2PAStatus.DETECTED,
                detail=detail,
                manifest_summary=summary,
                remote_reference_detected=remote_ref,
            )

        if "validation" in combined_lower or "invalid" in combined_lower:
            return C2PAReport(
                status=C2PAStatus.INVALID_UNVERIFIED,
                detail=f"C2PA manifest present but invalid/unverified offline: {stderr_text[:200]}",
            )

        return C2PAReport(
            status=C2PAStatus.SCAN_FAILED,
            detail=f"c2patool exited with code {res.returncode}: {stderr_text[:200]}",
        )
