"""PDF metadata engine powered by pikepdf (qpdf).

Guarantees:
- Full rewrite (non-incremental) so removed metadata is not left in older PDF revisions.
- Skips encrypted/password-protected and digitally signed PDFs safely with clear warnings.
- Warns if PDF/A or PDF/UA conformance metadata is detected.
- Preserves pages, page geometry, fonts, text, links, bookmarks, forms, annotations, attachments.
- Never rasterizes, flattens, or re-compresses page content.
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path

import pikepdf

from metadata_cleaner.core.models import (
    CleaningPolicy,
    DetectionResult,
    IntegrityCheck,
    MetadataDisposition,
    MetadataRecord,
)
from metadata_cleaner.engines.base import BaseEngine, CleanOutput, ScanOutput

DOCINFO_REMOVABLE_KEYS = {
    "/Title",
    "/Author",
    "/Subject",
    "/Keywords",
    "/Creator",
    "/Producer",
    "/CreationDate",
    "/ModDate",
    "/Trapped",
}


class PDFEngine(BaseEngine):
    supported_formats = {"pdf"}
    name = "PDFEngine (pikepdf/qpdf)"

    def is_available(self) -> bool:
        return pikepdf is not None

    def get_version(self) -> str:
        return f"pikepdf {pikepdf.__version__} (qpdf {pikepdf.__libqpdf_version__})"

    def _has_digital_signature(self, pdf: pikepdf.Pdf) -> bool:
        try:
            acro = pdf.Root.get("/AcroForm")
            if acro is not None:
                sig_flags = acro.get("/SigFlags")
                if sig_flags is not None and int(sig_flags) > 0:
                    return True
                fields = acro.get("/Fields")
                if fields is not None:
                    for field in fields:
                        ft = field.get("/FT")
                        if ft is not None and str(ft) == "/Sig":
                            return True
            for page in pdf.pages:
                annots = page.get("/Annots")
                if annots is not None:
                    for annot in annots:
                        if str(annot.get("/FT", "")) == "/Sig" or str(annot.get("/Subtype", "")) == "/Widget" and annot.get("/V") and str(annot.get("/V").get("/Type", "")) == "/Sig":
                            return True
        except Exception:
            pass
        return False

    def _detect_pdfa_or_pdfua(self, pdf: pikepdf.Pdf) -> list[str]:
        found: list[str] = []
        try:
            with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
                for k in meta.keys():
                    kl = k.lower()
                    if "pdfaid:" in kl:
                        if "PDF/A" not in found:
                            found.append("PDF/A")
                    if "pdfuaid:" in kl:
                        if "PDF/UA" not in found:
                            found.append("PDF/UA")
        except Exception:
            pass
        return found

    def scan(
        self,
        input_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> ScanOutput:
        warnings: list[str] = []
        limitations = [
            "Metadata cleaning is NOT redaction: visible text, images, annotations, and attachments remain unchanged."
        ]
        records: list[MetadataRecord] = []

        try:
            pdf = pikepdf.open(input_path)
        except pikepdf.PasswordError:
            msg = "PDF is password-protected or encrypted and cannot be processed safely."
            return ScanOutput(
                warnings=[msg],
                limitations=limitations,
                can_clean=False,
                block_reason=msg,
                engine_name=self.name,
                engine_version=self.get_version(),
            )
        except Exception as exc:
            msg = f"PDF failed to open cleanly: {exc}"
            return ScanOutput(
                warnings=[msg],
                limitations=limitations,
                can_clean=False,
                block_reason=msg,
                engine_name=self.name,
                engine_version=self.get_version(),
            )

        with pdf:
            if pdf.is_encrypted:
                msg = "PDF is encrypted; skipped to avoid altering security handlers."
                return ScanOutput(
                    warnings=[msg],
                    limitations=limitations,
                    can_clean=False,
                    block_reason=msg,
                    engine_name=self.name,
                    engine_version=self.get_version(),
                )

            if self._has_digital_signature(pdf):
                msg = "Digital signature detected in PDF. Skipped by default because rewriting invalidates signatures."
                warnings.append(msg)
                return ScanOutput(
                    warnings=warnings,
                    limitations=limitations,
                    can_clean=False,
                    block_reason=msg,
                    engine_name=self.name,
                    engine_version=self.get_version(),
                )

            standards = self._detect_pdfa_or_pdfua(pdf)
            if standards:
                warnings.append(
                    f"Conformance metadata detected ({', '.join(standards)}). "
                    "Removing XMP metadata may affect archival/accessibility conformance."
                )

            # 1. DocumentInfo dictionary
            if pdf.docinfo:
                for key in list(pdf.docinfo.keys()):
                    k_str = str(key)
                    val_str = str(pdf.docinfo[key]).strip()
                    if not val_str:
                        continue
                    clean_name = k_str.lstrip("/")
                    records.append(
                        MetadataRecord(
                            key=f"PDFInfo:{clean_name}",
                            normalized_key=f"pdf:info:{clean_name.lower()}",
                            group="PDF Info",
                            value=val_str,
                            scanner="pikepdf",
                            disposition=MetadataDisposition.REMOVABLE,
                            reason="DocumentInfo metadata entry",
                        )
                    )

            # 2. XMP metadata stream
            if "/Metadata" in pdf.Root:
                try:
                    with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
                        for k in list(meta.keys()):
                            val = meta.get(k)
                            val_str = str(val).strip() if val is not None else ""
                            if not val_str:
                                continue
                            records.append(
                                MetadataRecord(
                                    key=f"XMP:{k}",
                                    normalized_key=f"pdf:xmp:{k.lower()}",
                                    group="PDF XMP",
                                    value=val_str,
                                    scanner="pikepdf",
                                    disposition=MetadataDisposition.REMOVABLE,
                                    reason="XMP metadata stream field",
                                )
                            )
                except Exception:
                    records.append(
                        MetadataRecord(
                            key="XMP:RawMetadataStream",
                            normalized_key="pdf:xmp:raw",
                            group="PDF XMP",
                            value="Present (unparsed XMP stream)",
                            scanner="pikepdf",
                            disposition=MetadataDisposition.REMOVABLE,
                            reason="XMP metadata stream",
                        )
                    )

        return ScanOutput(
            records=records,
            warnings=warnings,
            limitations=limitations,
            can_clean=True,
            engine_name=self.name,
            engine_version=self.get_version(),
        )

    def clean(
        self,
        input_path: Path,
        staged_output_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> CleanOutput:
        staged_output_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with pikepdf.open(input_path) as pdf:
                if pdf.is_encrypted:
                    return CleanOutput(
                        success=False,
                        error_code="PDF_ENCRYPTED",
                        error_message="Encrypted PDF skipped.",
                    )
                if self._has_digital_signature(pdf):
                    return CleanOutput(
                        success=False,
                        error_code="PDF_SIGNED",
                        error_message="Signed PDF skipped to preserve digital signature.",
                    )

                # Clear all DocumentInfo keys
                for key in list(pdf.docinfo.keys()):
                    del pdf.docinfo[key]

                # Remove Root /Metadata XMP stream completely so no stale XMP or Producer/Creator remains
                if "/Metadata" in pdf.Root:
                    del pdf.Root["/Metadata"]

                # Also remove page-level /Metadata streams if present
                for page in pdf.pages:
                    if "/Metadata" in page.obj:
                        del page.obj["/Metadata"]

                # Full rewrite (non-incremental) without injecting pikepdf Producer/XMP
                save_kwargs: dict = {
                    "linearize": False,
                    "fix_metadata_version": False,
                }
                try:
                    pdf.save(staged_output_path, **save_kwargs)
                except TypeError:
                    # Fallback for pikepdf versions without fix_metadata_version
                    pdf.save(staged_output_path, linearize=False)

        except Exception as exc:
            return CleanOutput(
                success=False,
                error_code="PDF_CLEAN_FAILED",
                error_message=f"PDF cleaning failed: {exc}",
            )

        return CleanOutput(
            success=True,
            output_path=staged_output_path,
            limitations=[
                "Full non-incremental PDF rewrite completed. Visible page text, annotations, and attachments are preserved."
            ],
        )

    def verify(
        self,
        input_path: Path,
        staged_output_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> tuple[list[IntegrityCheck], list[MetadataRecord], list[str]]:
        checks: list[IntegrityCheck] = []
        warnings: list[str] = []

        try:
            with pikepdf.open(input_path) as src, pikepdf.open(staged_output_path) as out:
                pages_ok = len(src.pages) == len(out.pages)
                checks.append(
                    IntegrityCheck(
                        "Page count preserved",
                        pages_ok,
                        f"Before {len(src.pages)}, After {len(out.pages)}",
                    )
                )

                geom_ok = True
                content_ok = True
                if pages_ok:
                    for idx, (sp, op) in enumerate(zip(src.pages, out.pages)):
                        if list(sp.MediaBox) != list(op.MediaBox):
                            geom_ok = False
                            warnings.append(f"Page {idx + 1} MediaBox changed.")
                            break
                        s_bytes = sp.Contents.read_bytes() if sp.get("/Contents") and hasattr(sp.Contents, "read_bytes") else b""
                        o_bytes = op.Contents.read_bytes() if op.get("/Contents") and hasattr(op.Contents, "read_bytes") else b""
                        if hashlib.sha256(s_bytes).hexdigest() != hashlib.sha256(o_bytes).hexdigest():
                            content_ok = False
                            warnings.append(f"Page {idx + 1} content stream hash changed.")
                            break

                checks.append(
                    IntegrityCheck(
                        "Page geometry preserved",
                        geom_ok,
                        "All page MediaBox dimensions identical." if geom_ok else "Page geometry mismatch.",
                    )
                )
                checks.append(
                    IntegrityCheck(
                        "Page content streams preserved",
                        content_ok,
                        "All page content streams match byte-for-byte." if content_ok else "Content stream mismatch.",
                    )
                )
        except Exception as exc:
            checks.append(IntegrityCheck("PDF reopen verification", False, str(exc)))
            return checks, [], [str(exc)]

        rescan = self.scan(staged_output_path, detection, policy, cancel_event=cancel_event)
        return checks, rescan.records, warnings
