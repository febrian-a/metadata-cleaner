"""File inspection detail dialog showing Before, After, Differences, Integrity, C2PA, and Warnings.

Never renders active HTML or clickable external links from untrusted metadata values.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from metadata_cleaner.core.models import FileResult, MetadataRecord


def _truncate(val: str, limit: int = 140) -> str:
    if len(val) <= limit:
        return val
    return val[: limit - 3] + "..."


class DetailDialog(QDialog):
    def __init__(self, result: FileResult, parent=None) -> None:
        super().__init__(parent)
        self.result = result
        self.setWindowTitle(f"Details — {result.input_path.name}")
        self.resize(840, 580)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Header summary
        title = QLabel(self.result.input_path.name)
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        fmt_name = self.result.detection.display_name if self.result.detection else "Unknown"
        meta_line = QLabel(
            f"Format: {fmt_name}  ·  Status: {self.result.status.value}  ·  "
            f"Engine: {self.result.engine_name or 'None'} ({self.result.engine_version or '-'})"
        )
        meta_line.setObjectName("MutedLabel")
        meta_line.setWordWrap(True)
        layout.addWidget(meta_line)

        if self.result.output_path:
            out_lbl = QLabel(f"Output: {self.result.output_path}")
            out_lbl.setObjectName("MutedLabel")
            out_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(out_lbl)

        tabs = QTabWidget()
        tabs.addTab(self._build_diff_tab(), "Differences")
        tabs.addTab(self._build_records_table(self.result.before_metadata), f"Before ({len(self.result.before_metadata)})")
        tabs.addTab(self._build_records_table(self.result.after_metadata), f"After ({len(self.result.after_metadata)})")
        tabs.addTab(self._build_integrity_tab(), "Integrity & C2PA")
        tabs.addTab(self._build_warnings_tab(), "Warnings & Limits")
        layout.addWidget(tabs, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def _build_records_table(self, records: list[MetadataRecord]) -> QWidget:
        table = QTableWidget(len(records), 5)
        table.setHorizontalHeaderLabels(["Group", "Key", "Value (plain text)", "Disposition", "Reason"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)

        for row, rec in enumerate(records):
            table.setItem(row, 0, QTableWidgetItem(rec.group))
            table.setItem(row, 1, QTableWidgetItem(rec.key))
            val_item = QTableWidgetItem(_truncate(rec.value))
            val_item.setToolTip(rec.value[:1000])
            table.setItem(row, 2, val_item)
            table.setItem(row, 3, QTableWidgetItem(rec.disposition.value))
            table.setItem(row, 4, QTableWidgetItem(rec.reason))
        return table

    def _build_diff_tab(self) -> QWidget:
        widget = QWidget()
        v = QVBoxLayout(widget)
        d = self.result.diff
        summary = QLabel(
            f"Removed: {d.removed_count}  ·  Remaining: {d.remaining_count}  ·  "
            f"Added/Generated: {d.added_generated_count}  ·  Changed: {d.changed_count}"
        )
        summary.setObjectName("SectionTitle")
        v.addWidget(summary)

        combined: list[MetadataRecord] = []
        combined.extend(d.removed)
        combined.extend(d.added_generated)
        combined.extend(d.remaining)
        v.addWidget(self._build_records_table(combined), 1)
        return widget

    def _build_integrity_tab(self) -> QWidget:
        widget = QWidget()
        v = QVBoxLayout(widget)
        v.setSpacing(10)

        c2pa_box = QPlainTextEdit()
        c2pa_box.setReadOnly(True)
        c2pa_box.setMaximumHeight(110)
        c2pa_text = (
            f"C2PA / Content Credentials Status: {self.result.c2pa.status.value}\n"
            f"Detail: {self.result.c2pa.detail}"
        )
        if self.result.c2pa.manifest_summary:
            c2pa_text += f"\nSummary: {self.result.c2pa.manifest_summary}"
        if self.result.sha256_input:
            c2pa_text += f"\nInput SHA-256:  {self.result.sha256_input}"
        if self.result.sha256_output:
            c2pa_text += f"\nOutput SHA-256: {self.result.sha256_output}"
        c2pa_box.setPlainText(c2pa_text)
        v.addWidget(c2pa_box)

        table = QTableWidget(len(self.result.integrity_checks), 3)
        table.setHorizontalHeaderLabels(["Check", "Result", "Details"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        for row, chk in enumerate(self.result.integrity_checks):
            table.setItem(row, 0, QTableWidgetItem(chk.name))
            status_str = "Not checked" if not chk.checked else ("PASS" if chk.passed else "FAIL")
            table.setItem(row, 1, QTableWidgetItem(status_str))
            table.setItem(row, 2, QTableWidgetItem(chk.detail))

        v.addWidget(table, 1)
        return widget

    def _build_warnings_tab(self) -> QWidget:
        box = QPlainTextEdit()
        box.setReadOnly(True)
        lines: list[str] = []
        if self.result.error_message:
            lines.append(f"ERROR ({self.result.error_code or 'ERR'}): {self.result.error_message}")
            lines.append("")
        if self.result.warnings:
            lines.append("Warnings:")
            for w in self.result.warnings:
                lines.append(f"- {w}")
            lines.append("")
        if self.result.limitations:
            lines.append("Known Limitations / Unchecked Areas:")
            for lim in self.result.limitations:
                lines.append(f"- {lim}")
        if not lines:
            lines.append("No warnings or errors recorded.")
        box.setPlainText("\n".join(lines))
        return box
