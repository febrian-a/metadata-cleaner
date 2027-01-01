"""Format detection tests across all priority formats and malformed/mismatched edge cases."""

from __future__ import annotations

from metadata_cleaner.core.detection import detect_format
from tests.fixtures.generator import FixtureBundle


def test_detect_priority_formats(fixture_bundle: FixtureBundle) -> None:
    cases = [
        (fixture_bundle.jpeg, "jpeg", True),
        (fixture_bundle.png, "png", True),
        (fixture_bundle.webp, "webp", True),
        (fixture_bundle.docx, "docx", True),
        (fixture_bundle.xlsx, "xlsx", True),
        (fixture_bundle.pptx, "pptx", True),
        (fixture_bundle.pdf, "pdf", True),
        (fixture_bundle.mp4, "mp4", True),
        (fixture_bundle.mov, "mov", True),
        (fixture_bundle.mkv, "mkv", True),
        (fixture_bundle.webm, "webm", True),
        (fixture_bundle.mp3, "mp3", True),
        (fixture_bundle.flac, "flac", True),
        (fixture_bundle.wav, "wav", True),
        (fixture_bundle.m4a, "m4a", True),
    ]
    for path, expected_id, expected_supported in cases:
        det = detect_format(path)
        assert det.format_id == expected_id, f"{path.name}: got {det.format_id}, expected {expected_id}"
        assert det.is_supported is expected_supported
        assert det.extension_mismatch is False


def test_detect_renamed_and_extensionless(fixture_bundle: FixtureBundle) -> None:
    det_txt = detect_format(fixture_bundle.renamed_jpg_as_txt)
    assert det_txt.format_id == "jpeg"
    assert det_txt.extension_mismatch is True
    assert det_txt.suggested_ext == ".jpg"

    det_noext = detect_format(fixture_bundle.no_ext_png)
    assert det_noext.format_id == "png"
    assert det_noext.extension_mismatch is True
    assert det_noext.suggested_ext == ".png"


def test_detect_unsupported_and_malformed(fixture_bundle: FixtureBundle) -> None:
    det_zip = detect_format(fixture_bundle.plain_zip)
    assert det_zip.format_id == "zip"
    assert det_zip.is_supported is False

    det_ole = detect_format(fixture_bundle.ole_fake)
    assert det_ole.format_id == "ole_legacy"
    assert det_ole.is_supported is False

    det_macro = detect_format(fixture_bundle.docm_macro)
    assert det_macro.format_id == "docm"
    assert det_macro.is_supported is False

    det_zero = detect_format(fixture_bundle.zero_byte)
    assert det_zero.format_id == "unknown"
    assert det_zero.is_supported is False

    det_trunc = detect_format(fixture_bundle.truncated_jpg)
    assert det_trunc.is_supported is False

    det_unk = detect_format(fixture_bundle.unknown_bin)
    assert det_unk.format_id == "unknown"
    assert det_unk.is_supported is False
