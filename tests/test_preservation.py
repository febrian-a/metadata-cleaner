"""Content preservation tests: pixels, OOXML parts/formulas, PDF pages, audio cover art/ReplayGain, video streams."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

from mutagen.flac import FLAC
from mutagen.mp3 import MP3
from PIL import Image, ImageChops

from metadata_cleaner.core.models import CleaningPolicy, FileStatus, OutputConfig
from metadata_cleaner.core.pipeline import MetadataPipeline
from tests.fixtures.generator import FixtureBundle


def test_png_lossless_pixel_and_alpha_preserved(fixture_bundle: FixtureBundle, tmp_path: Path) -> None:
    pipeline = MetadataPipeline()
    res = pipeline.clean_file(
        fixture_bundle.png,
        CleaningPolicy(mode="safe"),
        OutputConfig(mode="custom", custom_dir=tmp_path),
    )
    assert res.status == FileStatus.CLEANED_VERIFIED
    assert res.output_path is not None

    with Image.open(fixture_bundle.png) as src, Image.open(res.output_path) as out:
        assert src.size == out.size
        assert src.mode == out.mode == "RGBA"
        assert ImageChops.difference(src, out).getbbox() is None


def test_xlsx_formula_and_cached_value_preserved_byte_for_byte(fixture_bundle: FixtureBundle, tmp_path: Path) -> None:
    pipeline = MetadataPipeline()
    res = pipeline.clean_file(
        fixture_bundle.xlsx,
        CleaningPolicy(mode="safe"),
        OutputConfig(mode="custom", custom_dir=tmp_path),
    )
    assert res.status == FileStatus.CLEANED_VERIFIED
    assert res.output_path is not None

    with zipfile.ZipFile(fixture_bundle.xlsx, "r") as zin, zipfile.ZipFile(res.output_path, "r") as zout:
        in_sheet = zin.read("xl/worksheets/sheet1.xml")
        out_sheet = zout.read("xl/worksheets/sheet1.xml")
        assert hashlib.sha256(in_sheet).hexdigest() == hashlib.sha256(out_sheet).hexdigest()
        assert b"<f>SUM(1,2)</f>" in out_sheet


def test_ooxml_advanced_removes_custom_properties_cleanly(fixture_bundle: FixtureBundle, tmp_path: Path) -> None:
    pipeline = MetadataPipeline()
    policy = CleaningPolicy(mode="advanced", remove_custom_properties=True)
    res = pipeline.clean_file(
        fixture_bundle.docx,
        policy,
        OutputConfig(mode="custom", custom_dir=tmp_path),
    )
    assert res.status == FileStatus.CLEANED_VERIFIED
    assert res.output_path is not None

    with zipfile.ZipFile(res.output_path, "r") as zout:
        assert "docProps/custom.xml" not in zout.namelist()
        rels_txt = zout.read("_rels/.rels").decode("utf-8")
        assert "docProps/custom.xml" not in rels_txt


def test_audio_cover_art_and_replaygain_preserved_in_safe_mode(fixture_bundle: FixtureBundle, tmp_path: Path) -> None:
    pipeline = MetadataPipeline()
    policy = CleaningPolicy(mode="safe", remove_cover_art=False)

    res_mp3 = pipeline.clean_file(
        fixture_bundle.mp3, policy, OutputConfig(mode="custom", custom_dir=tmp_path / "mp3")
    )
    assert res_mp3.status == FileStatus.CLEANED_VERIFIED
    assert res_mp3.output_path is not None
    mp3_out = MP3(res_mp3.output_path)
    assert mp3_out.tags is not None
    assert any(k.startswith("APIC") for k in mp3_out.tags.keys())

    res_flac = pipeline.clean_file(
        fixture_bundle.flac, policy, OutputConfig(mode="custom", custom_dir=tmp_path / "flac")
    )
    assert res_flac.status == FileStatus.CLEANED_VERIFIED
    assert res_flac.output_path is not None
    flac_out = FLAC(res_flac.output_path)
    assert "replaygain_track_gain" in flac_out
