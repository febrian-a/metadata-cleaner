"""Safe ZIP inspection utilities with ZIP-bomb, traversal, and encryption protection."""

from __future__ import annotations

import posixpath
import zipfile
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MAX_ENTRIES = 10_000
DEFAULT_MAX_TOTAL_UNCOMPRESSED = 512 * 1024 * 1024  # 512 MiB
DEFAULT_MAX_ENTRY_UNCOMPRESSED = 128 * 1024 * 1024  # 128 MiB
DEFAULT_MAX_COMPRESSION_RATIO = 100.0


class UnsafeZipError(Exception):
    """Raised when a ZIP archive fails security or structural safety checks."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ZipSafetyReport:
    entry_count: int
    total_uncompressed_bytes: int
    total_compressed_bytes: int
    max_ratio: float
    entry_names: tuple[str, ...]
    encrypted: bool = False


def is_safe_zip_member_path(name: str) -> bool:
    if not name:
        return False
    if "\x00" in name:
        return False
    if name.startswith("/") or name.startswith("\\"):
        return False
    # Reject Windows drive letters like C:...
    if len(name) >= 2 and name[1] == ":":
        return False
    normalized = name.replace("\\", "/")
    parts = normalized.split("/")
    if any(part == ".." for part in parts):
        return False
    collapsed = posixpath.normpath(normalized)
    if collapsed.startswith("../") or collapsed == ".." or collapsed.startswith("/"):
        return False
    return True


def inspect_zip_safety(
    path: Path,
    *,
    max_entries: int = DEFAULT_MAX_ENTRIES,
    max_total_uncompressed: int = DEFAULT_MAX_TOTAL_UNCOMPRESSED,
    max_entry_uncompressed: int = DEFAULT_MAX_ENTRY_UNCOMPRESSED,
    max_compression_ratio: float = DEFAULT_MAX_COMPRESSION_RATIO,
) -> ZipSafetyReport:
    """Inspect ZIP central directory safely without extracting to disk."""
    try:
        zf = zipfile.ZipFile(path, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise UnsafeZipError("ZIP_INVALID", f"Invalid or corrupted ZIP container: {exc}") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > max_entries:
            raise UnsafeZipError(
                "ZIP_TOO_MANY_ENTRIES",
                f"Archive contains {len(infos)} entries (limit: {max_entries}).",
            )

        seen_names: set[str] = set()
        total_uncompressed = 0
        total_compressed = 0
        max_ratio = 0.0
        encrypted = False
        names: list[str] = []

        for info in infos:
            name = info.filename
            if not is_safe_zip_member_path(name):
                raise UnsafeZipError(
                    "ZIP_PATH_TRAVERSAL",
                    f"Unsafe archive member path detected: {name!r}",
                )

            norm_key = name.replace("\\", "/")
            if norm_key in seen_names:
                raise UnsafeZipError(
                    "ZIP_DUPLICATE_ENTRY",
                    f"Ambiguous duplicate archive entry detected: {norm_key!r}",
                )
            seen_names.add(norm_key)
            names.append(name)

            if info.flag_bits & 0x1:
                encrypted = True

            if info.file_size > max_entry_uncompressed:
                raise UnsafeZipError(
                    "ZIP_ENTRY_TOO_LARGE",
                    f"Archive entry {name!r} uncompressed size ({info.file_size} B) exceeds limit.",
                )

            total_uncompressed += info.file_size
            total_compressed += info.compress_size

            if total_uncompressed > max_total_uncompressed:
                raise UnsafeZipError(
                    "ZIP_TOTAL_SIZE_EXCEEDED",
                    f"Total uncompressed size ({total_uncompressed} B) exceeds limit ({max_total_uncompressed} B).",
                )

            if info.file_size > 4096:
                if info.compress_size == 0:
                    raise UnsafeZipError(
                        "ZIP_SUSPICIOUS_RATIO",
                        f"Archive entry {name!r} has zero compressed size with non-trivial payload.",
                    )
                ratio = info.file_size / info.compress_size
                if ratio > max_ratio:
                    max_ratio = ratio
                if ratio > max_compression_ratio:
                    raise UnsafeZipError(
                        "ZIP_BOMB_RATIO",
                        f"Archive entry {name!r} compression ratio ({ratio:.1f}x) exceeds safety limit ({max_compression_ratio:.0f}x).",
                    )

        if encrypted:
            raise UnsafeZipError(
                "ZIP_ENCRYPTED",
                "ZIP archive contains encrypted entries and cannot be processed safely.",
            )

        return ZipSafetyReport(
            entry_count=len(infos),
            total_uncompressed_bytes=total_uncompressed,
            total_compressed_bytes=total_compressed,
            max_ratio=max_ratio,
            entry_names=tuple(names),
            encrypted=False,
        )


def read_zip_member_bounded(zf: zipfile.ZipFile, name: str, max_bytes: int = 32 * 1024 * 1024) -> bytes:
    """Read a ZIP member with a hard streaming byte ceiling."""
    with zf.open(name, "r") as stream:
        data = stream.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise UnsafeZipError(
                "ZIP_MEMBER_READ_LIMIT",
                f"Member {name!r} exceeded read safety ceiling of {max_bytes} bytes.",
            )
        return data
