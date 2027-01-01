"""Synthetic test fixture generator with unique canary metadata for all priority formats.

Never uses private user files or third-party copyrighted media.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pikepdf
from mutagen.flac import FLAC
from mutagen.id3 import APIC, COMM, TALB, TIT2, TPE1
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover
from PIL import Image, PngImagePlugin

CANARY_AUTHOR = "CANARY_AUTHOR_99182_PRIVATE"
CANARY_TITLE = "CANARY_TITLE_77412_SECRET"
CANARY_COMMENT = "CANARY_COMMENT_33819_GPS_TEST"
CANARY_COMPANY = "CANARY_CORP_55102_INTERNAL"


@dataclass
class FixtureBundle:
    root: Path
    jpeg: Path
    png: Path
    webp: Path
    docx: Path
    xlsx: Path
    pptx: Path
    pdf: Path
    pdf_encrypted: Path
    pdf_signed: Path
    mp4: Path
    mov: Path
    mkv: Path
    webm: Path
    mp3: Path
    flac: Path
    wav: Path
    m4a: Path
    plain_zip: Path
    ole_fake: Path
    zero_byte: Path
    truncated_jpg: Path
    unknown_bin: Path
    renamed_jpg_as_txt: Path
    no_ext_png: Path
    unicode_jpg: Path
    docm_macro: Path
    docx_signed: Path


def _run(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Fixture generation failed: {' '.join(cmd)}\n{res.stderr}")


def _make_jpeg(path: Path) -> Path:
    img = Image.new("RGB", (64, 48), color=(40, 120, 200))
    img.save(path, format="JPEG", quality=92)
    exiftool = shutil.which("exiftool")
    if exiftool:
        _run([
            exiftool,
            "-overwrite_original",
            f"-Artist={CANARY_AUTHOR}",
            f"-XPComment={CANARY_COMMENT}",
            f"-XMP:Creator={CANARY_AUTHOR}",
            f"-XMP:Title={CANARY_TITLE}",
            "-GPSLatitude=37.7749",
            "-GPSLongitude=-122.4194",
            "-Orientation#=1",
            str(path),
        ])
    return path


def _make_png(path: Path) -> Path:
    img = Image.new("RGBA", (48, 48), color=(10, 180, 90, 200))
    meta = PngImagePlugin.PngInfo()
    meta.add_text("Author", CANARY_AUTHOR)
    meta.add_text("Title", CANARY_TITLE)
    meta.add_text("Comment", CANARY_COMMENT)
    img.save(path, format="PNG", pnginfo=meta)
    return path


def _make_webp(path: Path) -> Path:
    img = Image.new("RGBA", (48, 48), color=(90, 60, 210, 220))
    img.save(path, format="WEBP", lossless=True)
    exiftool = shutil.which("exiftool")
    if exiftool:
        _run([
            exiftool,
            "-overwrite_original",
            f"-EXIF:Artist={CANARY_AUTHOR}",
            f"-XMP:Description={CANARY_COMMENT}",
            str(path),
        ])
    return path


def _make_ooxml(path: Path, kind: str, *, with_macro: bool = False, with_sig: bool = False) -> Path:
    core_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
 xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:dcterms="http://purl.org/dc/terms/"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>{CANARY_TITLE}</dc:title>
  <dc:creator>{CANARY_AUTHOR}</dc:creator>
  <cp:lastModifiedBy>{CANARY_AUTHOR}</cp:lastModifiedBy>
  <dc:description>{CANARY_COMMENT}</dc:description>
  <cp:revision>3</cp:revision>
</cp:coreProperties>"""

    app_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">
  <Application>Microsoft Office Test</Application>
  <Company>{CANARY_COMPANY}</Company>
  <Manager>{CANARY_AUTHOR}</Manager>
  <Pages>1</Pages>
</Properties>"""

    custom_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"
 xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
  <property fmtid="{{D5CDD505-2E9C-101B-9397-08002B2CF9AE}}" pid="2" name="SecretTag">
    <vt:lpwstr>{CANARY_COMMENT}</vt:lpwstr>
  </property>
</Properties>"""

    rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties" Target="docProps/custom.xml"/>
</Relationships>"""

    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
  <Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
  <Override PartName="/docProps/custom.xml" ContentType="application/vnd.openxmlformats-officedocument.custom-properties+xml"/>
</Types>"""

    if kind == "docx":
        main_part = ("word/document.xml", b"<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'><w:body><w:p><w:r><w:t>Hello preserved DOCX text</w:t></w:r></w:p></w:body></w:document>")
    elif kind == "xlsx":
        main_part = ("xl/worksheets/sheet1.xml", b"<worksheet xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'><sheetData><row r='1'><c r='A1'><f>SUM(1,2)</f><v>3</v></c></row></sheetData></worksheet>")
    else:
        main_part = ("ppt/slides/slide1.xml", b"<p:sld xmlns:p='http://schemas.openxmlformats.org/presentationml/2006/main'><p:cSld><p:spTree/></p:cSld></p:sld>")

    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("docProps/core.xml", core_xml)
        zf.writestr("docProps/app.xml", app_xml)
        zf.writestr("docProps/custom.xml", custom_xml)
        zf.writestr(main_part[0], main_part[1])
        if with_macro:
            zf.writestr("word/vbaProject.bin", b"FAKE_VBA_BINARY")
        if with_sig:
            zf.writestr("_xmlsignatures/sig1.xml", b"<Signature/>")
    return path


def _make_pdfs(root: Path) -> tuple[Path, Path, Path]:
    pdf_path = root / "sample.pdf"
    with pikepdf.new() as pdf:
        pdf.add_blank_page(page_size=(595, 842))
        pdf.docinfo["/Author"] = CANARY_AUTHOR
        pdf.docinfo["/Title"] = CANARY_TITLE
        pdf.docinfo["/Subject"] = CANARY_COMMENT
        with pdf.open_metadata() as meta:
            meta["dc:creator"] = [CANARY_AUTHOR]
            meta["dc:title"] = CANARY_TITLE
        pdf.save(pdf_path)

    enc_path = root / "encrypted.pdf"
    with pikepdf.new() as pdf:
        pdf.add_blank_page(page_size=(595, 842))
        pdf.save(
            enc_path,
            encryption=pikepdf.Encryption(owner="ownerpass", user="userpass", R=6),
        )

    signed_path = root / "signed.pdf"
    with pikepdf.new() as pdf:
        pdf.add_blank_page(page_size=(595, 842))
        sig_field = pikepdf.Dictionary(FT=pikepdf.Name("/Sig"), T="Signature1")
        pdf.Root["/AcroForm"] = pikepdf.Dictionary(
            SigFlags=3,
            Fields=pikepdf.Array([pdf.make_indirect(sig_field)]),
        )
        pdf.save(signed_path)

    return pdf_path, enc_path, signed_path


def _make_videos(root: Path) -> tuple[Path, Path, Path, Path]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required to build video test fixtures")

    mp4 = root / "sample.mp4"
    mov = root / "sample.mov"
    mkv = root / "sample.mkv"
    webm = root / "sample.webm"

    # Short 1-second synthetic video+audio with canary global + stream metadata
    _run([
        ffmpeg, "-y",
        "-f", "lavfi", "-i", "color=c=blue:s=160x120:d=1:r=15",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
        "-c:v", "mpeg4", "-c:a", "aac",
        "-metadata", f"title={CANARY_TITLE}",
        "-metadata", f"artist={CANARY_AUTHOR}",
        "-metadata", f"comment={CANARY_COMMENT}",
        "-metadata:s:a:0", "language=eng",
        str(mp4),
    ])

    _run([
        ffmpeg, "-y", "-i", str(mp4), "-c", "copy",
        "-metadata", f"title={CANARY_TITLE}",
        "-metadata", f"comment={CANARY_COMMENT}",
        str(mov),
    ])

    _run([
        ffmpeg, "-y", "-i", str(mp4), "-c", "copy",
        "-metadata", f"title={CANARY_TITLE}",
        "-metadata", f"artist={CANARY_AUTHOR}",
        str(mkv),
    ])

    _run([
        ffmpeg, "-y",
        "-f", "lavfi", "-i", "color=c=green:s=160x120:d=1:r=15",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
        "-c:v", "libvpx", "-c:a", "libopus",
        "-metadata", f"title={CANARY_TITLE}",
        "-metadata", f"comment={CANARY_COMMENT}",
        str(webm),
    ])

    return mp4, mov, mkv, webm


def _make_audios(root: Path) -> tuple[Path, Path, Path, Path]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required to build audio test fixtures")

    mp3_path = root / "sample.mp3"
    flac_path = root / "sample.flac"
    wav_path = root / "sample.wav"
    m4a_path = root / "sample.m4a"

    _run([ffmpeg, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:a", "libmp3lame", str(mp3_path)])
    audio_mp3 = MP3(mp3_path)
    if audio_mp3.tags is None:
        audio_mp3.add_tags()
    audio_mp3.tags.add(TPE1(encoding=3, text=CANARY_AUTHOR))
    audio_mp3.tags.add(TIT2(encoding=3, text=CANARY_TITLE))
    audio_mp3.tags.add(TALB(encoding=3, text=CANARY_COMPANY))
    audio_mp3.tags.add(COMM(encoding=3, lang="eng", desc="", text=CANARY_COMMENT))
    # Embed tiny synthetic JPEG cover art to verify Safe Clean preserves cover art by default
    tiny_jpg = root / "_cover_tmp.jpg"
    Image.new("RGB", (16, 16), color=(100, 100, 100)).save(tiny_jpg, "JPEG")
    audio_mp3.tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=tiny_jpg.read_bytes()))
    audio_mp3.save()

    _run([ffmpeg, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:a", "flac", str(flac_path)])
    audio_flac = FLAC(flac_path)
    audio_flac["artist"] = CANARY_AUTHOR
    audio_flac["title"] = CANARY_TITLE
    audio_flac["comment"] = CANARY_COMMENT
    audio_flac["replaygain_track_gain"] = "-3.50 dB"
    audio_flac.save()

    _run([
        ffmpeg, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
        "-c:a", "pcm_s16le",
        "-metadata", f"artist={CANARY_AUTHOR}",
        "-metadata", f"title={CANARY_TITLE}",
        str(wav_path),
    ])

    _run([ffmpeg, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:a", "aac", str(m4a_path)])
    audio_m4a = MP4(m4a_path)
    audio_m4a["\xa9ART"] = [CANARY_AUTHOR]
    audio_m4a["\xa9nam"] = [CANARY_TITLE]
    audio_m4a["\xa9cmt"] = [CANARY_COMMENT]
    audio_m4a["covr"] = [MP4Cover(tiny_jpg.read_bytes(), imageformat=MP4Cover.FORMAT_JPEG)]
    audio_m4a.save()
    tiny_jpg.unlink(missing_ok=True)

    return mp3_path, flac_path, wav_path, m4a_path


def build_all_fixtures(root: Path) -> FixtureBundle:
    root.mkdir(parents=True, exist_ok=True)

    jpeg = _make_jpeg(root / "sample.jpg")
    png = _make_png(root / "sample.png")
    webp = _make_webp(root / "sample.webp")

    docx = _make_ooxml(root / "sample.docx", "docx")
    xlsx = _make_ooxml(root / "sample.xlsx", "xlsx")
    pptx = _make_ooxml(root / "sample.pptx", "pptx")
    docm_macro = _make_ooxml(root / "macro.docm", "docx", with_macro=True)
    docx_signed = _make_ooxml(root / "signed.docx", "docx", with_sig=True)

    pdf, pdf_encrypted, pdf_signed = _make_pdfs(root)
    mp4, mov, mkv, webm = _make_videos(root)
    mp3, flac, wav, m4a = _make_audios(root)

    plain_zip = root / "archive.zip"
    with zipfile.ZipFile(plain_zip, "w") as zf:
        zf.writestr("hello.txt", "just a plain zip")

    ole_fake = root / "legacy.doc"
    ole_fake.write_bytes(b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1" + b"\x00" * 512)

    zero_byte = root / "empty.jpg"
    zero_byte.write_bytes(b"")

    truncated_jpg = root / "truncated.jpg"
    truncated_jpg.write_bytes(b"\xFF\xD8\xFF\xE0\x00\x10")

    unknown_bin = root / "random.dat"
    unknown_bin.write_bytes(b"NOT_A_KNOWN_FORMAT_HEADER_1234567890")

    renamed_jpg_as_txt = root / "disguised.txt"
    shutil.copyfile(jpeg, renamed_jpg_as_txt)

    no_ext_png = root / "image_without_extension"
    shutil.copyfile(png, no_ext_png)

    unicode_jpg = root / "Foto Liburan Blitar — 2026 (Salinan).jpg"
    shutil.copyfile(jpeg, unicode_jpg)

    return FixtureBundle(
        root=root,
        jpeg=jpeg,
        png=png,
        webp=webp,
        docx=docx,
        xlsx=xlsx,
        pptx=pptx,
        pdf=pdf,
        pdf_encrypted=pdf_encrypted,
        pdf_signed=pdf_signed,
        mp4=mp4,
        mov=mov,
        mkv=mkv,
        webm=webm,
        mp3=mp3,
        flac=flac,
        wav=wav,
        m4a=m4a,
        plain_zip=plain_zip,
        ole_fake=ole_fake,
        zero_byte=zero_byte,
        truncated_jpg=truncated_jpg,
        unknown_bin=unknown_bin,
        renamed_jpg_as_txt=renamed_jpg_as_txt,
        no_ext_png=no_ext_png,
        unicode_jpg=unicode_jpg,
        docm_macro=docm_macro,
        docx_signed=docx_signed,
    )
