"""End-to-end cleaning & verification tests across all 15 priority formats (no mocks)."""

from __future__ import annotations

from pathlib import Path

import pytest

from metadata_cleaner.core.models import CleaningPolicy, FileStatus, OutputConfig
from metadata_cleaner.core.pipeline import MetadataPipeline
from metadata_cleaner.core.verification import compute_file_sha256
from tests.fixtures.generator import (
    CANARY_AUTHOR,
    CANARY_COMMENT,
    CANARY_COMPANY,
    CANARY_TITLE,
    FixtureBundle,
)


def _assert_no_canary_in_records(records) -> None:
    for r in records:
        if r.group == 'OOXML Custom':
            continue  # Custom properties are opt-in in Advanced mode
        for canary in (CANARY_AUTHOR, CANARY_TITLE, CANARY_COMMENT, CANARY_COMPANY):
            assert canary not in r.value, f"Canary '{canary}' remained in tag {r.key}: {r.value}"


@pytest.mark.parametrize(
    "attr_name",
    [
        "jpeg",
        "png",
        "webp",
        "docx",
        "xlsx",
        "pptx",
        "pdf",
        "mp4",
        "mov",
        "mkv",
        "webm",
        "mp3",
        "flac",
        "wav",
        "m4a",
    ],
)
def test_clean_and_verify_priority_format(
    fixture_bundle: FixtureBundle,
    tmp_path: Path,
    attr_name: str,
) -> None:
    src: Path = getattr(fixture_bundle, attr_name)
    original_hash = compute_file_sha256(src)

    pipeline = MetadataPipeline()
    policy = CleaningPolicy(mode="safe", compute_sha256=True)
    out_cfg = OutputConfig(mode="custom", custom_dir=tmp_path / "out", append_suffix=True, suffix="_cleaned")

    res = pipeline.clean_file(src, policy, out_cfg)

    # Original file MUST remain completely untouched
    assert compute_file_sha256(src) == original_hash

    assert res.status == FileStatus.CLEANED_VERIFIED, (
        f"{attr_name} failed: status={res.status}, err={res.error_message}, warnings={res.warnings}"
    )
    assert res.output_path is not None and res.output_path.is_file()
    assert res.diff.removed_count >= 1
    assert all(c.passed for c in res.integrity_checks if c.checked)

    # Verify canary metadata is gone from after_metadata
    _assert_no_canary_in_records(res.after_metadata)


def test_idempotence_second_run_no_removable_metadata(fixture_bundle: FixtureBundle, tmp_path: Path) -> None:
    pipeline = MetadataPipeline()
    policy = CleaningPolicy(mode="safe", copy_when_no_removable=False)
    out_cfg = OutputConfig(mode="custom", custom_dir=tmp_path / "out1")

    res1 = pipeline.clean_file(fixture_bundle.pdf, policy, out_cfg)
    assert res1.status == FileStatus.CLEANED_VERIFIED
    assert res1.output_path is not None

    out_cfg2 = OutputConfig(mode="custom", custom_dir=tmp_path / "out2")
    res2 = pipeline.clean_file(res1.output_path, policy, out_cfg2)
    assert res2.status == FileStatus.NO_REMOVABLE_METADATA
    assert res2.output_path is None  # Avoid creating unnecessary copy when disabled


def test_unicode_filename_and_collision_resolution(fixture_bundle: FixtureBundle, tmp_path: Path) -> None:
    pipeline = MetadataPipeline()
    policy = CleaningPolicy(mode="safe")
    out_cfg = OutputConfig(mode="custom", custom_dir=tmp_path / "out_uni")

    res1 = pipeline.clean_file(fixture_bundle.unicode_jpg, policy, out_cfg)
    res2 = pipeline.clean_file(fixture_bundle.unicode_jpg, policy, out_cfg)

    assert res1.status == FileStatus.CLEANED_VERIFIED
    assert res2.status == FileStatus.CLEANED_VERIFIED
    assert res1.output_path != res2.output_path
    assert res1.output_path is not None and res2.output_path is not None
    assert "_cleaned_2" in res2.output_path.name


def test_signed_and_encrypted_files_skipped_safely(fixture_bundle: FixtureBundle, tmp_path: Path) -> None:
    pipeline = MetadataPipeline()
    policy = CleaningPolicy(mode="safe")
    out_cfg = OutputConfig(mode="custom", custom_dir=tmp_path / "out_skip")

    for path in (fixture_bundle.pdf_encrypted, fixture_bundle.pdf_signed, fixture_bundle.docx_signed, fixture_bundle.docm_macro):
        res = pipeline.clean_file(path, policy, out_cfg)
        assert res.status == FileStatus.UNSUPPORTED
        assert res.output_path is None
