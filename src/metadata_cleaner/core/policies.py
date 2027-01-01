"""Cleaning policy defaults and portable JSON settings storage."""

from __future__ import annotations

import json
from pathlib import Path

from metadata_cleaner.core.models import AppSettings, CleaningPolicy, OutputConfig
from metadata_cleaner.utils.resources import resolve_portable_paths


def default_safe_policy(settings: AppSettings | None = None) -> CleaningPolicy:
    return CleaningPolicy(
        mode="safe",
        remove_embedded_descriptive=False,
        remove_thumbnails=False,
        remove_c2pa=False,
        remove_comments_and_reviews=False,
        remove_custom_properties=False,
        remove_optional_attachments=False,
        remove_cover_art=False,
        copy_when_no_removable=settings.copy_when_no_removable if settings else False,
        compute_sha256=settings.compute_sha256 if settings else True,
    )


def output_config_from_settings(settings: AppSettings, input_root: Path | None = None) -> OutputConfig:
    custom = Path(settings.output_custom_dir) if settings.output_custom_dir else None
    return OutputConfig(
        mode=settings.output_mode,
        subfolder_name=settings.output_subfolder or "Cleaned",
        custom_dir=custom,
        append_suffix=settings.append_suffix,
        suffix=settings.suffix if settings.suffix else "_cleaned",
        preserve_relative_structure=settings.preserve_relative_structure,
        input_root=input_root,
    )


def load_settings(settings_path: Path | None = None) -> tuple[AppSettings, str | None]:
    warning: str | None = None
    if settings_path is None:
        portable = resolve_portable_paths()
        warning = portable.warning
        settings_path = portable.data_dir / "settings.json"

    if not settings_path.is_file():
        return AppSettings(), warning

    try:
        raw = json.loads(settings_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return AppSettings.from_dict(raw), warning
    except (OSError, ValueError):
        pass
    return AppSettings(), warning


def save_settings(settings: AppSettings, settings_path: Path | None = None) -> bool:
    if settings_path is None:
        portable = resolve_portable_paths()
        settings_path = portable.data_dir / "settings.json"

    try:
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = settings_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(settings.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(settings_path)
        return True
    except OSError:
        return False
