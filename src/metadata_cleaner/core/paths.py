"""Path handling, deduplication, safe folder discovery, staging, and atomic output commit."""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from pathlib import Path

from metadata_cleaner.core.models import DetectionResult, OutputConfig

STAGING_PREFIX = "mc_stage_"
MARKER_FILENAME = ".mc_staging_owner.pid"


def canonical_path(path: Path) -> Path:
    try:
        return path.resolve(strict=False)
    except OSError:
        return path.absolute()


def is_same_physical_file(a: Path, b: Path) -> bool:
    try:
        if not a.exists() or not b.exists():
            return False
        return os.path.samefile(a, b)
    except OSError:
        return canonical_path(a) == canonical_path(b)


def collect_input_files(
    inputs: list[Path],
    *,
    recursive: bool = True,
    max_files: int = 1000,
    ignore_output_subfolder: str = "Cleaned",
    ignore_custom_dir: Path | None = None,
) -> tuple[list[tuple[Path, Path | None]], list[str]]:
    """Expand files/folders safely without following symlinks/junctions or re-reading output dirs.

    Returns list of (file_path, input_root_folder_or_None) and warning strings.
    """
    seen: set[Path] = set()
    collected: list[tuple[Path, Path | None]] = []
    warnings: list[str] = []
    ignore_custom_canon = canonical_path(ignore_custom_dir) if ignore_custom_dir else None

    def _add_file(fp: Path, root: Path | None) -> bool:
        if len(collected) >= max_files:
            return False
        if fp.is_symlink():
            warnings.append(f"Skipped symlink: {fp}")
            return True
        canon = canonical_path(fp)
        if canon in seen:
            return True
        if ignore_custom_canon and (canon.parent == ignore_custom_canon or ignore_custom_canon in canon.parents):
            return True
        if fp.is_file():
            seen.add(canon)
            collected.append((fp, root))
        return True

    for item in inputs:
        if item.is_symlink():
            warnings.append(f"Skipped symlink input: {item}")
            continue
        if item.is_file():
            if not _add_file(item, None):
                warnings.append(f"Queue limit ({max_files} files) reached; remaining files skipped.")
                break
        elif item.is_dir():
            root_dir = item
            if not recursive:
                try:
                    for child in sorted(item.iterdir()):
                        if child.is_file():
                            if not _add_file(child, root_dir):
                                warnings.append(f"Queue limit ({max_files} files) reached.")
                                return collected, warnings
                except OSError as exc:
                    warnings.append(f"Cannot scan folder {item}: {exc}")
            else:
                for dirpath, dirnames, filenames in os.walk(item, followlinks=False):
                    cur_dir = Path(dirpath)
                    # Prune symlinks, junctions, and output folders in-place
                    pruned: list[str] = []
                    for d in sorted(dirnames):
                        sub = cur_dir / d
                        if sub.is_symlink():
                            continue
                        if ignore_output_subfolder and d.lower() == ignore_output_subfolder.lower():
                            continue
                        if ignore_custom_canon and canonical_path(sub) == ignore_custom_canon:
                            continue
                        pruned.append(d)
                    dirnames[:] = pruned

                    for fname in sorted(filenames):
                        fp = cur_dir / fname
                        if not _add_file(fp, root_dir):
                            warnings.append(f"Queue limit ({max_files} files) reached; remaining files skipped.")
                            return collected, warnings
        else:
            warnings.append(f"Input path does not exist: {item}")

    return collected, warnings


def resolve_output_path(
    input_path: Path,
    detection: DetectionResult | None,
    config: OutputConfig,
) -> Path:
    """Compute a non-overwriting deterministic output path."""
    if config.mode == "custom" and config.custom_dir:
        base_dir = config.custom_dir
        if config.preserve_relative_structure and config.input_root:
            try:
                rel_parent = input_path.parent.relative_to(config.input_root)
                target_dir = base_dir / rel_parent
            except ValueError:
                target_dir = base_dir
        else:
            target_dir = base_dir
    else:
        target_dir = input_path.parent / (config.subfolder_name or "Cleaned")

    stem = input_path.stem
    ext = input_path.suffix
    if detection and detection.extension_mismatch and detection.suggested_ext:
        ext = detection.suggested_ext
    elif not ext and detection and detection.canonical_ext:
        ext = detection.canonical_ext

    suffix = config.suffix if config.append_suffix else ""
    candidate = target_dir / f"{stem}{suffix}{ext}"

    # Deterministic collision resolution & never overwrite input
    counter = 2
    while candidate.exists() or canonical_path(candidate) == canonical_path(input_path):
        if suffix:
            candidate = target_dir / f"{stem}{suffix}_{counter}{ext}"
        else:
            candidate = target_dir / f"{stem}_{counter}{ext}"
        counter += 1

    return candidate


def check_disk_space(target_dir: Path, required_bytes: int, safety_factor: float = 2.2) -> tuple[bool, str]:
    """Preflight free disk space check before processing large files."""
    check_dir = target_dir
    while not check_dir.exists() and check_dir != check_dir.parent:
        check_dir = check_dir.parent
    try:
        usage = shutil.disk_usage(check_dir)
    except OSError as exc:
        return True, f"Could not verify free disk space: {exc}"

    needed = int(max(required_bytes * safety_factor, 10 * 1024 * 1024))
    if usage.free < needed:
        return (
            False,
            f"Insufficient disk space on {check_dir}: need ~{needed // (1024 * 1024)} MiB, "
            f"available {usage.free // (1024 * 1024)} MiB.",
        )
    return True, ""


def create_job_staging_dir(base_dir: Path | None = None) -> Path:
    """Create a unique staging directory owned by this process PID."""
    root = base_dir if base_dir is not None else Path(tempfile.gettempdir())
    root.mkdir(parents=True, exist_ok=True)
    stage_dir = root / f"{STAGING_PREFIX}{os.getpid()}_{uuid.uuid4().hex[:8]}"
    stage_dir.mkdir(parents=True, exist_ok=False)
    (stage_dir / MARKER_FILENAME).write_text(str(os.getpid()), encoding="utf-8")
    return stage_dir


def cleanup_staging_dir(stage_dir: Path | None) -> None:
    if stage_dir is None or not stage_dir.exists():
        return
    if not (stage_dir / MARKER_FILENAME).exists():
        return
    shutil.rmtree(stage_dir, ignore_errors=True)


def _is_pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def cleanup_orphan_staging_dirs(base_dir: Path | None = None) -> int:
    """Remove only orphan staging folders created by dead Metadata Cleaner processes."""
    root = base_dir if base_dir is not None else Path(tempfile.gettempdir())
    removed = 0
    if not root.is_dir():
        return 0
    try:
        for entry in root.iterdir():
            if not entry.is_dir() or not entry.name.startswith(STAGING_PREFIX):
                continue
            marker = entry / MARKER_FILENAME
            if not marker.is_file():
                continue
            try:
                pid = int(marker.read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                continue
            if not _is_pid_running(pid):
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
    except OSError:
        pass
    return removed


def commit_staged_file(staged_file: Path, final_output: Path, original_input: Path) -> Path:
    """Atomically publish verified staged file to final_output without touching original_input."""
    if is_same_physical_file(final_output, original_input):
        raise ValueError("Refusing to overwrite original input file.")

    final_output.parent.mkdir(parents=True, exist_ok=True)
    # Try atomic os.replace if on same filesystem; fallback to copy-to-temp-in-dest + os.replace
    try:
        os.replace(staged_file, final_output)
        return final_output
    except OSError:
        tmp_dest = final_output.parent / f".{final_output.name}.{uuid.uuid4().hex[:6]}.tmp"
        try:
            shutil.copyfile(staged_file, tmp_dest)
            os.replace(tmp_dest, final_output)
            staged_file.unlink(missing_ok=True)
            return final_output
        except Exception:
            tmp_dest.unlink(missing_ok=True)
            raise
