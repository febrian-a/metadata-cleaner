"""Safe report export (JSON, CSV, static HTML).

Security guarantees:
- Raw metadata values are EXCLUDED by default (`include_values=False`).
- CSV cells neutralize formula injection (`=`, `+`, `-`, `@`, `\\t`, `\\r`).
- HTML output strictly escapes all dynamic text and emits no active scripts or links.
"""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime, timezone
from pathlib import Path

from metadata_cleaner import __version__
from metadata_cleaner.core.models import FileResult

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in _CSV_FORMULA_PREFIXES:
        return "'" + text
    return text


def export_report_json(
    results: list[FileResult],
    dest: Path,
    *,
    include_values: bool = False,
) -> Path:
    payload = {
        "application": "Metadata Cleaner",
        "version": __version__,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "includes_raw_metadata_values": include_values,
        "privacy_notice": (
            "WARNING: This report contains raw original metadata values."
            if include_values
            else "Summary report only; raw personal metadata values omitted."
        ),
        "total_files": len(results),
        "files": [r.to_summary_dict(include_values=include_values) for r in results],
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return dest


def export_report_csv(
    results: list[FileResult],
    dest: Path,
    *,
    include_values: bool = False,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    headers = [
        "File Name",
        "Format",
        "Status",
        "Input Size (B)",
        "Output Size (B)",
        "Tags Before",
        "Tags Removed",
        "Tags Remaining",
        "Tags Generated",
        "Integrity Passed",
        "C2PA Status",
        "Output Path",
        "Warnings",
        "Error",
    ]
    if include_values:
        headers.append("Removed Tag Keys & Values (Sensitive)")

    with dest.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for r in results:
            row: list[object] = [
                r.input_path.name,
                r.detection.display_name if r.detection else "Unknown",
                r.status.value,
                r.input_size,
                r.output_size if r.output_size is not None else "",
                len(r.before_metadata),
                r.diff.removed_count,
                r.diff.remaining_count,
                r.diff.added_generated_count,
                "Yes" if all(c.passed for c in r.integrity_checks if c.checked) else "No",
                r.c2pa.status.value,
                str(r.output_path) if r.output_path else "",
                "; ".join(r.warnings),
                r.error_message,
            ]
            if include_values:
                vals = "; ".join(f"{rec.key}={rec.value[:120]}" for rec in r.diff.removed)
                row.append(vals)
            writer.writerow([sanitize_csv_cell(v) for v in row])
    return dest


def export_report_html(
    results: list[FileResult],
    dest: Path,
    *,
    include_values: bool = False,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    notice = (
        "WARNING: This report includes original metadata values."
        if include_values
        else "Summary report only. Original metadata values are excluded by default."
    )
    rows_html: list[str] = []
    for r in results:
        fmt = html.escape(r.detection.display_name if r.detection else "Unknown")
        status = html.escape(r.status.value)
        name = html.escape(r.input_path.name)
        warnings_str = html.escape("; ".join(r.warnings))
        err_str = html.escape(r.error_message)
        integ = "Pass" if all(c.passed for c in r.integrity_checks if c.checked) else "Fail"
        rows_html.append(
            f"<tr><td>{name}</td><td>{fmt}</td><td>{status}</td>"
            f"<td>{len(r.before_metadata)}</td><td>{r.diff.removed_count}</td>"
            f"<td>{r.diff.remaining_count}</td><td>{integ}</td>"
            f"<td>{html.escape(r.c2pa.status.value)}</td>"
            f"<td>{warnings_str}</td><td>{err_str}</td></tr>"
        )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Metadata Cleaner Report</title>
<style>
body {{ font-family: "Segoe UI", system-ui, sans-serif; background: #FAFAFA; color: #171717; margin: 24px; }}
h1 {{ font-size: 20px; margin-bottom: 4px; }}
p.meta {{ color: #737373; font-size: 13px; margin-top: 0; }}
table {{ border-collapse: collapse; width: 100%; background: #FFFFFF; border: 1px solid #E5E5E5; font-size: 13px; }}
th, td {{ border: 1px solid #E5E5E5; padding: 8px 10px; text-align: left; vertical-align: top; }}
th {{ background: #F5F5F5; font-weight: 600; }}
</style>
</head>
<body>
<h1>Metadata Cleaner Report</h1>
<p class="meta">Version {html.escape(__version__)} &middot; Generated {html.escape(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"))} &middot; {html.escape(notice)}</p>
<table>
<thead>
<tr>
<th>File</th><th>Format</th><th>Status</th><th>Before</th><th>Removed</th><th>Remaining</th><th>Integrity</th><th>C2PA</th><th>Warnings</th><th>Error</th>
</tr>
</thead>
<tbody>
{"".join(rows_html)}
</tbody>
</table>
</body>
</html>
"""
    dest.write_text(doc, encoding="utf-8")
    return dest
