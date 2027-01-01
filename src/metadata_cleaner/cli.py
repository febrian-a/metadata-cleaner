"""Internal CLI entry point supporting --self-test, --scan, and --clean.

Never modifies original files. Uses the exact same MetadataPipeline as the GUI.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from metadata_cleaner import __app_name__, __version__
from metadata_cleaner.core.capabilities import build_capability_registry, get_engine_health
from metadata_cleaner.core.models import CleaningPolicy, OutputConfig
from metadata_cleaner.core.paths import cleanup_orphan_staging_dirs, collect_input_files
from metadata_cleaner.core.pipeline import MetadataPipeline
from metadata_cleaner.core.policies import default_safe_policy, load_settings
from metadata_cleaner.core.report import export_report_csv, export_report_html, export_report_json


def run_self_test() -> int:
    health = get_engine_health()
    registry = build_capability_registry()
    payload = {
        "app": __app_name__,
        "version": __version__,
        "engine_health": health,
        "supported_clean_formats": sorted(
            fmt for fmt, cap in registry.items() if cap.clean_available
        ),
        "unavailable_formats": sorted(
            fmt for fmt, cap in registry.items() if not cap.clean_available
        ),
    }
    print(json.dumps(payload, indent=2))
    # Require core engines: exiftool, ffmpeg/ffprobe, pikepdf, mutagen, defusedxml
    critical = ["exiftool", "ffmpeg", "ffprobe", "pikepdf", "mutagen", "defusedxml"]
    missing = [k for k in critical if not health.get(k, {}).get("available")]
    if missing:
        print(f"SELF-TEST WARNING: Missing critical engines: {', '.join(missing)}", file=sys.stderr)
        return 2
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="MetadataCleaner",
        description="Local-first, offline universal metadata inspector and cleaner.",
    )
    parser.add_argument("--version", action="version", version=f"{__app_name__} {__version__}")
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Verify bundled runtime engines and print capability JSON.",
    )
    parser.add_argument(
        "--scan",
        nargs="+",
        metavar="PATH",
        help="Scan file(s) or folder(s) without modifying anything and print JSON summary.",
    )
    parser.add_argument(
        "--clean",
        nargs="+",
        metavar="PATH",
        help="Clean file(s) or folder(s) to a separate output folder (originals preserved).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Custom output directory (default: Cleaned subfolder next to each input).",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Optional report output path (.json, .csv, or .html).",
    )
    parser.add_argument(
        "--include-values",
        action="store_true",
        help="Include raw metadata values in exported report (off by default for privacy).",
    )
    parser.add_argument(
        "--no-recursive",
        action="store_true",
        help="Do not recurse into subfolders when a folder is provided.",
    )
    return parser


def main_cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cleanup_orphan_staging_dirs()

    if args.self_test:
        return run_self_test()

    settings, _ = load_settings()
    pipeline = MetadataPipeline(settings)
    policy: CleaningPolicy = default_safe_policy(settings)

    if args.scan:
        files, warnings = collect_input_files(
            [Path(p) for p in args.scan],
            recursive=not args.no_recursive,
            max_files=settings.max_queue_files,
        )
        results = [pipeline.scan_file(fp, policy) for fp, _ in files]
        out = {
            "warnings": warnings,
            "files": [r.to_summary_dict(include_values=args.include_values) for r in results],
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        if args.report:
            _write_report(results, args.report, args.include_values)
        return 0

    if args.clean:
        files, warnings = collect_input_files(
            [Path(p) for p in args.clean],
            recursive=not args.no_recursive,
            max_files=settings.max_queue_files,
            ignore_custom_dir=args.output_dir,
        )
        results = []
        for fp, root in files:
            out_cfg = OutputConfig(
                mode="custom" if args.output_dir else "subfolder",
                subfolder_name=settings.output_subfolder,
                custom_dir=args.output_dir,
                append_suffix=settings.append_suffix,
                suffix=settings.suffix,
                preserve_relative_structure=settings.preserve_relative_structure,
                input_root=root,
            )
            results.append(pipeline.clean_file(fp, policy, out_cfg))

        out = {
            "warnings": warnings,
            "files": [r.to_summary_dict(include_values=args.include_values) for r in results],
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        if args.report:
            _write_report(results, args.report, args.include_values)

        any_failed = any(r.status.value == "Failed" for r in results)
        return 1 if any_failed else 0

    parser.print_help()
    return 0


def _write_report(results, dest: Path, include_values: bool) -> None:
    ext = dest.suffix.lower()
    if ext == ".csv":
        export_report_csv(results, dest, include_values=include_values)
    elif ext == ".html":
        export_report_html(results, dest, include_values=include_values)
    else:
        export_report_json(results, dest, include_values=include_values)
