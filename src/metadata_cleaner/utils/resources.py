"""Resource, executable, and portable data-path resolution.

Distinguishes between:
- Frozen PyInstaller onedir execution (`sys.frozen` / `sys._MEIPASS`)
- Source/development execution
Never downloads binaries at runtime and resolves bundled tools first.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PortablePaths:
    app_root: Path
    resources_root: Path
    tools_root: Path
    data_dir: Path
    data_writable: bool
    warning: str | None = None


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_app_root() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    # src/metadata_cleaner/utils/resources.py -> repo root is 3 levels up from src
    return Path(__file__).resolve().parents[3]


def get_resources_root() -> Path:
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve() / "metadata_cleaner" / "assets"
        return get_app_root() / "_internal" / "metadata_cleaner" / "assets"
    return Path(__file__).resolve().parents[1] / "assets"


def get_tools_root() -> Path:
    return get_app_root() / "tools"


def _is_dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".write_test_{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def resolve_portable_paths() -> PortablePaths:
    app_root = get_app_root()
    resources_root = get_resources_root()
    tools_root = get_tools_root()
    preferred_data = app_root / "data"

    if _is_dir_writable(preferred_data):
        return PortablePaths(
            app_root=app_root,
            resources_root=resources_root,
            tools_root=tools_root,
            data_dir=preferred_data,
            data_writable=True,
            warning=None,
        )

    fallback = Path(tempfile.gettempdir()) / "MetadataCleaner_SessionData"
    fallback.mkdir(parents=True, exist_ok=True)
    return PortablePaths(
        app_root=app_root,
        resources_root=resources_root,
        tools_root=tools_root,
        data_dir=fallback,
        data_writable=False,
        warning=(
            f"Application folder is read-only ({preferred_data}). "
            f"Using temporary session data directory: {fallback}"
        ),
    )


def find_bundled_tool(tool_name: str, allow_system_fallback: bool | None = None) -> Path | None:
    """Resolve external binary path.

    In frozen mode, defaults to bundled tools ONLY (never silently relies on system PATH).
    In non-frozen development/test mode, checks bundled tools/ first, then system PATH.
    """
    if allow_system_fallback is None:
        allow_system_fallback = not is_frozen()

    tools_root = get_tools_root()
    exe_suffix = ".exe" if os.name == "nt" else ""
    candidates: list[Path] = []

    if tool_name == "exiftool":
        candidates.extend([
            tools_root / "exiftool" / f"exiftool{exe_suffix}",
            tools_root / "exiftool" / "exiftool(-k).exe",
            tools_root / "exiftool" / "exiftool",
        ])
    elif tool_name in ("ffmpeg", "ffprobe"):
        candidates.extend([
            tools_root / "ffmpeg" / f"{tool_name}{exe_suffix}",
            tools_root / "ffmpeg" / "bin" / f"{tool_name}{exe_suffix}",
            tools_root / f"{tool_name}{exe_suffix}",
        ])
    elif tool_name == "c2patool":
        candidates.extend([
            tools_root / "c2pa" / f"c2patool{exe_suffix}",
            tools_root / "c2patool" / f"c2patool{exe_suffix}",
        ])
    else:
        candidates.append(tools_root / tool_name / f"{tool_name}{exe_suffix}")

    for cand in candidates:
        if cand.is_file():
            return cand.resolve()

    if allow_system_fallback:
        found = shutil.which(tool_name)
        if found:
            return Path(found).resolve()

    return None


def get_icon_path(name: str) -> Path:
    return get_resources_root() / "icons" / f"{name}.svg"
