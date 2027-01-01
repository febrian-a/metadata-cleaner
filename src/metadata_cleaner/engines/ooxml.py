"""Package-level OOXML metadata engine for DOCX, XLSX, and PPTX.

Guarantees:
- Bounded safe ZIP inspection (anti-ZIP-bomb, anti-traversal, duplicate guard).
- Safe XML parsing via defusedxml (no DTD, no external entities).
- Untouched content parts (document.xml, worksheets, slides, media, formulas) copied byte-for-byte.
- Digital signatures, macros, and encrypted packages are skipped cleanly.
- Tracked changes are reported, never silently accepted/rejected.
"""

from __future__ import annotations

import hashlib
import threading
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import defusedxml.ElementTree as DefusedET

from metadata_cleaner.core.models import (
    CleaningPolicy,
    DetectionResult,
    IntegrityCheck,
    MetadataDisposition,
    MetadataRecord,
)
from metadata_cleaner.engines.base import BaseEngine, CleanOutput, ScanOutput
from metadata_cleaner.utils.safe_zip import (
    UnsafeZipError,
    inspect_zip_safety,
    read_zip_member_bounded,
)

# XML namespaces
NS_CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_DCTERMS = "http://purl.org/dc/terms/"
NS_XSI = "http://www.w3.org/2001/XMLSchema-instance"
NS_EP = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
NS_CUSTOM = "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"

ET.register_namespace("cp", NS_CP)
ET.register_namespace("dc", NS_DC)
ET.register_namespace("dcterms", NS_DCTERMS)
ET.register_namespace("xsi", NS_XSI)

CORE_REMOVABLE_LOCAL_NAMES = {
    "creator",
    "lastModifiedBy",
    "title",
    "subject",
    "description",
    "keywords",
    "category",
    "contentStatus",
    "created",
    "modified",
    "lastPrinted",
    "revision",
    "identifier",
    "language",
    "version",
}

APP_REMOVABLE_LOCAL_NAMES = {
    "Company",
    "Manager",
    "Template",
    "HyperlinkBase",
}

APP_RETAINED_LOCAL_NAMES = {
    "Application",
    "AppVersion",
    "Pages",
    "Words",
    "Characters",
    "CharactersWithSpaces",
    "Lines",
    "Paragraphs",
    "Slides",
    "Notes",
    "HiddenSlides",
    "MMClips",
    "ScaleCrop",
    "DocSecurity",
    "SharedDoc",
    "LinksUpToDate",
    "HeadingPairs",
    "TitlesOfParts",
}


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


class OOXMLEngine(BaseEngine):
    supported_formats = {"docx", "xlsx", "pptx"}
    name = "OOXMLEngine (zipfile + defusedxml)"

    def is_available(self) -> bool:
        return True

    def get_version(self) -> str:
        import defusedxml

        return f"defusedxml {getattr(defusedxml, '__version__', 'installed')}"

    def scan(
        self,
        input_path: Path,
        detection: DetectionResult,
        policy: CleaningPolicy,
        cancel_event: threading.Event | None = None,
    ) -> ScanOutput:
        warnings: list[str] = []
        limitations = [
            "Structural validation only (XML/ZIP/part-hash integrity); visual Office rendering is not executed.",
            "Tracked changes are not automatically accepted or rejected.",
        ]

        try:
            safety = inspect_zip_safety(input_path)
        except UnsafeZipError as exc:
            return ScanOutput(
                warnings=[f"Security/structure check failed ({exc.code}): {exc.message}"],
                limitations=limitations,
                can_clean=False,
                block_reason=exc.message,
                engine_name=self.name,
                engine_version=self.get_version(),
            )

        names = set(safety.entry_names)
        # Check for digital signatures or VBA macros
        has_sig = any(n.startswith("_xmlsignatures/") for n in names)
        has_macro = any(n.lower().endswith("vbaproject.bin") for n in names)

        if has_sig:
            msg = "Digital signature detected (_xmlsignatures/). Cleaning is skipped by default to avoid invalidating the signature."
            warnings.append(msg)
            return ScanOutput(
                warnings=warnings,
                limitations=limitations,
                can_clean=False,
                block_reason=msg,
                engine_name=self.name,
                engine_version=self.get_version(),
            )

        if has_macro:
            msg = "VBA macro payload detected. Macro-enabled files are skipped for safety."
            warnings.append(msg)
            return ScanOutput(
                warnings=warnings,
                limitations=limitations,
                can_clean=False,
                block_reason=msg,
                engine_name=self.name,
                engine_version=self.get_version(),
            )

        records: list[MetadataRecord] = []
        try:
            with zipfile.ZipFile(input_path, "r") as zf:
                # 1. docProps/core.xml
                if "docProps/core.xml" in names:
                    core_bytes = read_zip_member_bounded(zf, "docProps/core.xml")
                    root = DefusedET.fromstring(core_bytes)
                    for child in root:
                        lname = _local_name(child.tag)
                        val = (child.text or "").strip()
                        if val:
                            disp = (
                                MetadataDisposition.REMOVABLE
                                if lname in CORE_REMOVABLE_LOCAL_NAMES
                                else MetadataDisposition.RETAINED_REQUIRED
                            )
                            records.append(
                                MetadataRecord(
                                    key=f"Core:{lname}",
                                    normalized_key=f"ooxml:core:{lname.lower()}",
                                    group="OOXML Core",
                                    value=val,
                                    scanner="ooxml",
                                    disposition=disp,
                                    reason="Personal/descriptive core document property"
                                    if disp == MetadataDisposition.REMOVABLE
                                    else "Structural core property",
                                )
                            )

                # 2. docProps/app.xml
                if "docProps/app.xml" in names:
                    app_bytes = read_zip_member_bounded(zf, "docProps/app.xml")
                    root = DefusedET.fromstring(app_bytes)
                    for child in root:
                        lname = _local_name(child.tag)
                        val = (child.text or "").strip()
                        if not val:
                            continue
                        if lname in APP_REMOVABLE_LOCAL_NAMES:
                            records.append(
                                MetadataRecord(
                                    key=f"App:{lname}",
                                    normalized_key=f"ooxml:app:{lname.lower()}",
                                    group="OOXML App",
                                    value=val,
                                    scanner="ooxml",
                                    disposition=MetadataDisposition.REMOVABLE,
                                    reason="Organizational/personal extended property",
                                )
                            )
                        elif lname in APP_RETAINED_LOCAL_NAMES:
                            records.append(
                                MetadataRecord(
                                    key=f"App:{lname}",
                                    normalized_key=f"ooxml:app:{lname.lower()}",
                                    group="OOXML App",
                                    value=val,
                                    scanner="ooxml",
                                    disposition=MetadataDisposition.RETAINED_REQUIRED,
                                    reason="Retained structural/statistical Office property",
                                )
                            )

                # 3. docProps/custom.xml
                if "docProps/custom.xml" in names:
                    custom_bytes = read_zip_member_bounded(zf, "docProps/custom.xml")
                    root = DefusedET.fromstring(custom_bytes)
                    for prop in root:
                        pname = prop.attrib.get("name", _local_name(prop.tag))
                        pval = "".join(prop.itertext()).strip()
                        disp = (
                            MetadataDisposition.REMOVABLE
                            if (policy.mode == "advanced" and policy.remove_custom_properties)
                            else MetadataDisposition.RETAINED_REQUIRED
                        )
                        records.append(
                            MetadataRecord(
                                key=f"Custom:{pname}",
                                normalized_key=f"ooxml:custom:{pname.lower()}",
                                group="OOXML Custom",
                                value=pval,
                                scanner="ooxml",
                                disposition=disp,
                                reason="Custom property (opt-in removal in Advanced mode)"
                                if disp != MetadataDisposition.REMOVABLE
                                else "Custom property scheduled for removal (Advanced opt-in)",
                            )
                        )

                # 4. Thumbnails
                for n in sorted(names):
                    if n.lower().startswith("docprops/thumbnail."):
                        disp = (
                            MetadataDisposition.REMOVABLE
                            if (policy.mode == "advanced" and policy.remove_thumbnails)
                            else MetadataDisposition.RETAINED_REQUIRED
                        )
                        records.append(
                            MetadataRecord(
                                key=f"Package:{n}",
                                normalized_key=f"ooxml:part:{n.lower()}",
                                group="OOXML Package",
                                value="Embedded preview thumbnail",
                                scanner="ooxml",
                                disposition=disp,
                                reason="Thumbnail preview (opt-in removal in Advanced mode)",
                            )
                        )

                # 5. Comments & tracked changes check
                comment_parts = [n for n in names if n.lower().endswith("comments.xml")]
                if comment_parts:
                    warnings.append(
                        f"Document contains comments ({', '.join(comment_parts)}). "
                        "Comments are preserved in Safe Clean."
                    )

                if "word/document.xml" in names:
                    doc_bytes = read_zip_member_bounded(zf, "word/document.xml")
                    if b"<w:ins " in doc_bytes or b"<w:del " in doc_bytes:
                        warnings.append(
                            "Tracked changes (revisions) detected in word/document.xml. "
                            "Revisions are content and are NOT automatically accepted or deleted."
                        )

        except Exception as exc:
            return ScanOutput(
                records=records,
                warnings=[f"XML parsing failed safely: {exc}"],
                limitations=limitations,
                can_clean=False,
                block_reason=f"Unsafe or malformed XML in OOXML package: {exc}",
                engine_name=self.name,
                engine_version=self.get_version(),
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
        try:
            inspect_zip_safety(input_path)
        except UnsafeZipError as exc:
            return CleanOutput(success=False, error_code=exc.code, error_message=exc.message)

        parts_to_remove: set[str] = set()
        staged_output_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            with zipfile.ZipFile(input_path, "r") as zin:
                names = set(zin.namelist())
                if policy.mode == "advanced" and policy.remove_custom_properties and "docProps/custom.xml" in names:
                    parts_to_remove.add("docProps/custom.xml")
                if policy.mode == "advanced" and policy.remove_thumbnails:
                    for n in names:
                        if n.lower().startswith("docprops/thumbnail."):
                            parts_to_remove.add(n)

                with zipfile.ZipFile(staged_output_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                    for info in zin.infolist():
                        if cancel_event and cancel_event.is_set():
                            return CleanOutput(
                                success=False,
                                cancelled=True,
                                error_code="CANCELLED",
                                error_message="Cancelled",
                            )
                        name = info.filename
                        if name in parts_to_remove:
                            continue

                        raw = read_zip_member_bounded(zin, name)
                        out_bytes = raw

                        if name == "docProps/core.xml":
                            out_bytes = self._clean_core_xml(raw)
                        elif name == "docProps/app.xml":
                            out_bytes = self._clean_app_xml(raw)
                        elif name == "[Content_Types].xml" and parts_to_remove:
                            out_bytes = self._prune_content_types(raw, parts_to_remove)
                        elif name == "_rels/.rels" and parts_to_remove:
                            out_bytes = self._prune_rels(raw, parts_to_remove)

                        # Preserve original entry metadata/compression method where valid
                        new_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                        new_info.compress_type = info.compress_type
                        new_info.external_attr = info.external_attr
                        zout.writestr(new_info, out_bytes)

        except Exception as exc:
            return CleanOutput(
                success=False,
                error_code="OOXML_CLEAN_FAILED",
                error_message=f"OOXML package cleaning failed: {exc}",
            )

        return CleanOutput(
            success=True,
            output_path=staged_output_path,
            limitations=[
                "Package-level edit completed; untouched XML/media parts preserved byte-for-byte on uncompressed payload."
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

        # 1. ZIP CRC & safety check
        try:
            inspect_zip_safety(staged_output_path)
            with zipfile.ZipFile(staged_output_path, "r") as zout:
                bad_member = zout.testzip()
                checks.append(
                    IntegrityCheck(
                        "ZIP CRC integrity",
                        bad_member is None,
                        "All ZIP entries passed CRC-32 check."
                        if bad_member is None
                        else f"Corrupted ZIP entry: {bad_member}",
                    )
                )
        except Exception as exc:
            checks.append(IntegrityCheck("ZIP structure check", False, str(exc)))
            return checks, [], [str(exc)]

        # 2. Verify untouched content parts have identical SHA-256 uncompressed payload
        modified_parts = {"docProps/core.xml", "docProps/app.xml", "[Content_Types].xml", "_rels/.rels"}
        try:
            with zipfile.ZipFile(input_path, "r") as zin, zipfile.ZipFile(staged_output_path, "r") as zout:
                out_names = set(zout.namelist())
                mismatched: list[str] = []
                checked_count = 0
                for name in zin.namelist():
                    if name in modified_parts:
                        continue
                    if name.startswith("docProps/") and name not in out_names:
                        continue
                    if name not in out_names:
                        mismatched.append(f"missing:{name}")
                        continue
                    h_in = hashlib.sha256(zin.read(name)).hexdigest()
                    h_out = hashlib.sha256(zout.read(name)).hexdigest()
                    if h_in != h_out:
                        mismatched.append(name)
                    checked_count += 1

                checks.append(
                    IntegrityCheck(
                        "Untouched content parts hash match",
                        len(mismatched) == 0,
                        f"All {checked_count} content/media/style parts match byte-for-byte."
                        if not mismatched
                        else f"Mismatched parts: {', '.join(mismatched[:5])}",
                    )
                )

                # 3. Verify modified XML files parse cleanly and no dangling rels exist
                xml_ok = True
                for part in ("docProps/core.xml", "docProps/app.xml", "[Content_Types].xml", "_rels/.rels"):
                    if part in out_names:
                        DefusedET.fromstring(zout.read(part))
                if "_rels/.rels" in out_names:
                    rels_root = DefusedET.fromstring(zout.read("_rels/.rels"))
                    for rel in rels_root:
                        target = rel.attrib.get("Target", "").lstrip("/")
                        target_mode = rel.attrib.get("TargetMode", "")
                        if target and target_mode.lower() != "external" and target not in out_names:
                            xml_ok = False
                            warnings.append(f"Dangling package relationship target: {target}")
                checks.append(
                    IntegrityCheck(
                        "XML & package relationships valid",
                        xml_ok,
                        "Modified XML parts and package relationships validated.",
                    )
                )
        except Exception as exc:
            checks.append(IntegrityCheck("OOXML content verification", False, str(exc)))
            warnings.append(str(exc))

        # 4. Re-scan after metadata
        rescan = self.scan(staged_output_path, detection, policy, cancel_event=cancel_event)
        return checks, rescan.records, warnings

    @staticmethod
    def _clean_core_xml(raw: bytes) -> bytes:
        root = DefusedET.fromstring(raw)
        to_remove = [child for child in list(root) if _local_name(child.tag) in CORE_REMOVABLE_LOCAL_NAMES]
        for child in to_remove:
            root.remove(child)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    @staticmethod
    def _clean_app_xml(raw: bytes) -> bytes:
        root = DefusedET.fromstring(raw)
        to_remove = [child for child in list(root) if _local_name(child.tag) in APP_REMOVABLE_LOCAL_NAMES]
        for child in to_remove:
            root.remove(child)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    @staticmethod
    def _prune_content_types(raw: bytes, removed_parts: set[str]) -> bytes:
        root = DefusedET.fromstring(raw)
        normalized_removed = {"/" + p.lstrip("/") for p in removed_parts}
        for child in list(root):
            if _local_name(child.tag) == "Override":
                part_name = child.attrib.get("PartName", "")
                if part_name in normalized_removed:
                    root.remove(child)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    @staticmethod
    def _prune_rels(raw: bytes, removed_parts: set[str]) -> bytes:
        root = DefusedET.fromstring(raw)
        normalized_removed = {p.lstrip("/") for p in removed_parts}
        for child in list(root):
            target = child.attrib.get("Target", "").lstrip("/")
            if target in normalized_removed:
                root.remove(child)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)
