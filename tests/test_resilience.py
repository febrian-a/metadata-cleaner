"""Resilience, safety guards, report escaping, and CLI end-to-end tests."""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

import pytest

from metadata_cleaner.cli import main_cli
from metadata_cleaner.core.detection import detect_format
from metadata_cleaner.core.models import CleaningPolicy, FileResult, FileStatus, MetadataRecord, OutputConfig
from metadata_cleaner.core.paths import (
    cleanup_orphan_staging_dirs,
    cleanup_staging_dir,
    create_job_staging_dir,
)
from metadata_cleaner.core.pipeline import MetadataPipeline
from metadata_cleaner.core.report import (
    export_report_csv,
    export_report_html,
    export_report_json,
    sanitize_csv_cell,
)
from metadata_cleaner.utils.safe_zip import UnsafeZipError, inspect_zip_safety
from tests.fixtures.generator import FixtureBundle


def test_zip_safety_guards(tmp_path: Path) -> None:
    # 1. Parent-directory member path rejected
    p1 = tmp_path / "bad_path.docx"
    bad_member = "/".join(["..", "..", "outside.txt"])
    with zipfile.ZipFile(p1, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr(bad_member, "blocked")
    with pytest.raises(UnsafeZipError) as exc1:
        inspect_zip_safety(p1)
    assert exc1.value.code == "ZIP_PATH_TRAVERSAL"
    assert detect_format(p1).is_supported is False

    # 2. Excessive compression ratio rejected
    p2 = tmp_path / "high_ratio.docx"
    with zipfile.ZipFile(p2, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", b"0" * (2 * 1024 * 1024))
    with pytest.raises(UnsafeZipError) as exc2:
        inspect_zip_safety(p2, max_compression_ratio=50.0)
    assert exc2.value.code == "ZIP_BOMB_RATIO"

    # 3. Duplicate member names rejected
    p3 = tmp_path / "dup.docx"
    with zipfile.ZipFile(p3, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<a/>")
        zf.writestr("word/document.xml", "<b/>")
    with pytest.raises(UnsafeZipError) as exc3:
        inspect_zip_safety(p3)
    assert exc3.value.code == "ZIP_DUPLICATE_ENTRY"


def test_filename_starting_with_dash_handled_safely(fixture_bundle: FixtureBundle, tmp_path: Path) -> None:
    tricky = tmp_path / "-flag-like-filename.jpg"
    shutil.copyfile(fixture_bundle.jpeg, tricky)
    res = MetadataPipeline().clean_file(
        tricky,
        CleaningPolicy(mode="safe"),
        OutputConfig(mode="custom", custom_dir=tmp_path / "out"),
    )
    assert res.status == FileStatus.CLEANED_VERIFIED
    assert res.output_path is not None and res.output_path.is_file()


def test_report_escaping_and_privacy_defaults(tmp_path: Path) -> None:
    assert sanitize_csv_cell("=SUM(A1:A2)").startswith("'")
    assert sanitize_csv_cell("+1+1").startswith("'")
    assert sanitize_csv_cell("-2+3").startswith("'")
    assert sanitize_csv_cell("@AVERAGE(A1:A2)").startswith("'")

    sample_result = FileResult(
        input_path=tmp_path / "=SUM(1,2).jpg",
        status=FileStatus.CLEANED_VERIFIED,
        before_metadata=[
            MetadataRecord(
                key="EXIF:Artist",
                normalized_key="exif:artist",
                group="EXIF",
                value="<b>bold</b> PRIVATE_VALUE_OMITTED_BY_DEFAULT",
                scanner="exiftool",
            )
        ],
        warnings=["<tag attr=test>warning</tag>"],
    )

    json_p = export_report_json([sample_result], tmp_path / "r.json", include_values=False)
    assert "PRIVATE_VALUE_OMITTED_BY_DEFAULT" not in json_p.read_text(encoding="utf-8")

    csv_p = export_report_csv([sample_result], tmp_path / "r.csv", include_values=False)
    csv_txt = csv_p.read_text(encoding="utf-8")
    assert "'=SUM(1,2).jpg" in csv_txt
    assert "PRIVATE_VALUE_OMITTED_BY_DEFAULT" not in csv_txt

    html_p = export_report_html([sample_result], tmp_path / "r.html", include_values=False)
    html_txt = html_p.read_text(encoding="utf-8")
    assert "<tag attr=test>" not in html_txt
    assert "&lt;tag attr=test&gt;" in html_txt


def test_staging_dir_creation_and_cleanup(tmp_path: Path) -> None:
    stage = create_job_staging_dir(tmp_path)
    assert stage.is_dir()
    cleanup_staging_dir(stage)
    assert not stage.exists()

    # Simulate orphan staging folder owned by a non-existent PID
    orphan = tmp_path / "mc_stage_999999_deadbeef"
    orphan.mkdir()
    (orphan / ".mc_staging_owner.pid").write_text("999999", encoding="utf-8")
    removed = cleanup_orphan_staging_dirs(tmp_path)
    assert removed >= 1
    assert not orphan.exists()


def test_cli_self_test_scan_and_clean(fixture_bundle: FixtureBundle, tmp_path: Path, capsys) -> None:
    rc_self = main_cli(["--self-test"])
    assert rc_self == 0
    out_self = json.loads(capsys.readouterr().out)
    assert "jpeg" in out_self["supported_clean_formats"]
    assert "pdf" in out_self["supported_clean_formats"]

    rc_scan = main_cli(["--scan", str(fixture_bundle.pdf)])
    assert rc_scan == 0
    out_scan = json.loads(capsys.readouterr().out)
    assert out_scan["files"][0]["status"] == "Ready"

    out_dir = tmp_path / "cli_out"
    report_p = tmp_path / "cli_report.json"
    rc_clean = main_cli(["--clean", str(fixture_bundle.pdf), "--output-dir", str(out_dir), "--report", str(report_p)])
    assert rc_clean == 0
    out_clean = json.loads(capsys.readouterr().out)
    assert out_clean["files"][0]["status"] == "Cleaned & Verified"
    assert report_p.is_file()
