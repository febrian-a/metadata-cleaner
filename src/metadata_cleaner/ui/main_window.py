"""Main PySide6 monochrome window for Metadata Cleaner.

Design:
- Ultra-clean monochrome Light/Dark/System UI, no branding/ads/sidebars/gradients.
- Native OS window chrome, 1080x740 initial, 760x540 minimum, DPI-aware.
- Drag & drop files/folders, auto-detect, background scan, Safe Clean default,
  collapsible Advanced opt-in options, real progress, detail inspection, report export.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from metadata_cleaner import __app_name__
from metadata_cleaner.core.models import AppSettings, CleaningPolicy, FileResult, FileStatus
from metadata_cleaner.core.paths import collect_input_files
from metadata_cleaner.core.pipeline import MetadataPipeline
from metadata_cleaner.core.policies import default_safe_policy, load_settings, save_settings
from metadata_cleaner.core.report import export_report_csv, export_report_html, export_report_json
from metadata_cleaner.ui.detail_panel import DetailDialog
from metadata_cleaner.ui.queue_model import QueueTableModel
from metadata_cleaner.ui.settings_dialog import SettingsDialog
from metadata_cleaner.ui.themes import build_qss, resolve_theme
from metadata_cleaner.ui.workers import CleanWorker, ScanWorker
from metadata_cleaner.utils.resources import get_icon_path


class DropZoneFrame(QFrame):
    paths_dropped = Signal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setProperty("dragActive", False)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setProperty("dragActive", True)
            self.style().unpolish(self)
            self.style().polish(self)
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.setProperty("dragActive", False)
        self.style().unpolish(self)
        self.style().polish(self)

    def dropEvent(self, event: QDropEvent) -> None:
        self.setProperty("dragActive", False)
        self.style().unpolish(self)
        self.style().polish(self)
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.paths_dropped.emit(paths)
            event.acceptProposedAction()


class MainWindow(QMainWindow):
    def __init__(self, settings: AppSettings | None = None) -> None:
        super().__init__()
        loaded_settings, portable_warning = load_settings()
        self.settings = settings or loaded_settings
        self.portable_warning = portable_warning
        self.pipeline = MetadataPipeline(self.settings)

        self._scan_thread: QThread | None = None
        self._scan_worker: ScanWorker | None = None
        self._clean_thread: QThread | None = None
        self._clean_worker: CleanWorker | None = None
        self._is_busy = False
        self._last_output_dir: Path | None = None

        self.setWindowTitle(__app_name__)
        self.resize(1080, 740)
        self.setMinimumSize(760, 540)
        self.setAcceptDrops(True)

        self.theme_tokens = resolve_theme(self.settings.theme)
        self.queue_model = QueueTableModel(self.theme_tokens, self)

        self._build_ui()
        self._apply_theme()

        if self.portable_warning:
            self.status_banner.setText(self.portable_warning)
            self.status_banner.setVisible(True)

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(12)

        # 1. Top Bar
        top_bar = QHBoxLayout()
        app_title = QLabel(__app_name__)
        app_title.setObjectName("SectionTitle")
        top_bar.addWidget(app_title)
        top_bar.addStretch(1)

        self.theme_btn = QPushButton("Theme")
        self.theme_btn.setToolTip("Toggle Light / Dark theme")
        self.theme_btn.clicked.connect(self._toggle_theme)
        top_bar.addWidget(self.theme_btn)

        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setToolTip("Open Settings & Format Support")
        self.settings_btn.clicked.connect(self._open_settings)
        top_bar.addWidget(self.settings_btn)
        root.addLayout(top_bar)

        # Optional warning banner (e.g., read-only portable dir)
        self.status_banner = QLabel("")
        self.status_banner.setObjectName("MutedLabel")
        self.status_banner.setWordWrap(True)
        self.status_banner.setVisible(False)
        root.addWidget(self.status_banner)

        # 2. Hero + DropZone
        hero_box = QVBoxLayout()
        hero_box.setSpacing(4)
        hero_title = QLabel("Clean your files.")
        hero_title.setObjectName("HeroTitle")
        hero_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero_sub = QLabel("Remove hidden metadata. Keep what matters.")
        hero_sub.setObjectName("HeroSubtitle")
        hero_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero_box.addWidget(hero_title)
        hero_box.addWidget(hero_sub)
        root.addLayout(hero_box)

        self.drop_zone = DropZoneFrame()
        self.drop_zone.paths_dropped.connect(self.add_paths)
        dz_layout = QVBoxLayout(self.drop_zone)
        dz_layout.setContentsMargins(24, 20, 24, 20)
        dz_layout.setSpacing(8)
        dz_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        dz_label = QLabel("Drop files or folders here")
        dz_label.setObjectName("SectionTitle")
        dz_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dz_layout.addWidget(dz_label)

        dz_btns = QHBoxLayout()
        dz_btns.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.select_files_btn = QPushButton("Select files")
        self.select_files_btn.clicked.connect(self._pick_files)
        self.select_folder_btn = QPushButton("Select folder")
        self.select_folder_btn.clicked.connect(self._pick_folder)
        dz_btns.addWidget(self.select_files_btn)
        dz_btns.addWidget(self.select_folder_btn)
        dz_layout.addLayout(dz_btns)

        dz_hint = QLabel("File formats detected automatically")
        dz_hint.setObjectName("MutedLabel")
        dz_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dz_layout.addWidget(dz_hint)
        root.addWidget(self.drop_zone)

        cat_strip = QLabel("Images · Documents · PDF · Video · Audio · Office")
        cat_strip.setObjectName("MutedLabel")
        cat_strip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(cat_strip)

        # 3. Queue section (hidden in empty state until files are added)
        self.queue_container = QWidget()
        qv = QVBoxLayout(self.queue_container)
        qv.setContentsMargins(0, 4, 0, 0)
        qv.setSpacing(8)

        q_header = QHBoxLayout()
        self.files_count_lbl = QLabel("Files (0)")
        self.files_count_lbl.setObjectName("SectionTitle")
        q_header.addWidget(self.files_count_lbl)
        q_header.addStretch(1)

        self.add_more_btn = QPushButton("Add more")
        self.add_more_btn.clicked.connect(self._pick_files)
        self.remove_sel_btn = QPushButton("Remove selected")
        self.remove_sel_btn.clicked.connect(self._remove_selected)
        self.clear_list_btn = QPushButton("Clear list")
        self.clear_list_btn.clicked.connect(self._clear_list)
        q_header.addWidget(self.add_more_btn)
        q_header.addWidget(self.remove_sel_btn)
        q_header.addWidget(self.clear_list_btn)
        qv.addLayout(q_header)

        self.table_view = QTableView()
        self.table_view.setModel(self.queue_model)
        self.table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table_view.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table_view.setAlternatingRowColors(False)
        self.table_view.verticalHeader().setVisible(False)
        self.table_view.setShowGrid(False)
        self.table_view.doubleClicked.connect(self._open_row_details)
        header = self.table_view.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        qv.addWidget(self.table_view, 1)

        self.queue_container.setVisible(False)
        root.addWidget(self.queue_container, 1)

        # Overall progress bar
        self.overall_progress = QProgressBar()
        self.overall_progress.setVisible(False)
        root.addWidget(self.overall_progress)

        # 4. Output bar
        out_row = QHBoxLayout()
        self.output_lbl = QLabel(self._format_output_label())
        self.output_lbl.setObjectName("MutedLabel")
        out_row.addWidget(self.output_lbl, 1)
        self.change_output_btn = QPushButton("Change...")
        self.change_output_btn.clicked.connect(self._change_output_folder)
        out_row.addWidget(self.change_output_btn)
        root.addLayout(out_row)

        # 5. Collapsible Advanced options drawer (opt-in, all default OFF)
        self.adv_panel = QFrame()
        self.adv_panel.setObjectName("Card")
        adv_layout = QVBoxLayout(self.adv_panel)
        adv_layout.setContentsMargins(14, 12, 14, 12)
        adv_layout.setSpacing(6)
        adv_warn = QLabel(
            "Advanced / Deep Clean (opt-in): Safe Clean is active by default. "
            "Enabling options below may remove extra metadata or previews."
        )
        adv_warn.setObjectName("MutedLabel")
        adv_warn.setWordWrap(True)
        adv_layout.addWidget(adv_warn)

        self.opt_custom_props = QCheckBox("Remove OOXML custom properties (docProps/custom.xml)")
        self.opt_thumbnails = QCheckBox("Remove embedded document thumbnails (docProps/thumbnail.*)")
        self.opt_cover_art = QCheckBox("Remove audio cover art (MP3/FLAC/M4A)")
        self.opt_copy_clean = QCheckBox("Create output copy even when no removable metadata is found")
        self.opt_copy_clean.setChecked(self.settings.copy_when_no_removable)
        adv_layout.addWidget(self.opt_custom_props)
        adv_layout.addWidget(self.opt_thumbnails)
        adv_layout.addWidget(self.opt_cover_art)
        adv_layout.addWidget(self.opt_copy_clean)
        self.adv_panel.setVisible(False)
        root.addWidget(self.adv_panel)

        # 6. Action bar
        action_row = QHBoxLayout()
        self.adv_toggle_btn = QPushButton("Advanced options ▸")
        self.adv_toggle_btn.setObjectName("GhostButton")
        self.adv_toggle_btn.clicked.connect(self._toggle_advanced)
        action_row.addWidget(self.adv_toggle_btn)

        self.inspect_btn = QPushButton("Inspect selected")
        self.inspect_btn.clicked.connect(self._inspect_selected)
        self.inspect_btn.setVisible(False)
        action_row.addWidget(self.inspect_btn)

        action_row.addStretch(1)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._cancel_jobs)
        self.cancel_btn.setVisible(False)
        action_row.addWidget(self.cancel_btn)

        self.clean_btn = QPushButton("Clean files")
        self.clean_btn.setObjectName("PrimaryButton")
        self.clean_btn.setEnabled(False)
        self.clean_btn.clicked.connect(self._start_clean)
        action_row.addWidget(self.clean_btn)
        root.addLayout(action_row)

        # 7. Post-completion actions bar
        self.post_row_widget = QWidget()
        post_row = QHBoxLayout(self.post_row_widget)
        post_row.setContentsMargins(0, 0, 0, 0)
        self.open_out_btn = QPushButton("Open output folder")
        self.open_out_btn.clicked.connect(self._open_output_folder)
        self.export_report_btn = QPushButton("Export report")
        self.export_report_btn.clicked.connect(self._export_report)
        self.retry_failed_btn = QPushButton("Retry failed")
        self.retry_failed_btn.clicked.connect(self._retry_failed)
        self.clear_completed_btn = QPushButton("Clear completed")
        self.clear_completed_btn.clicked.connect(self._clear_completed)
        post_row.addWidget(self.open_out_btn)
        post_row.addWidget(self.export_report_btn)
        post_row.addWidget(self.retry_failed_btn)
        post_row.addWidget(self.clear_completed_btn)
        post_row.addStretch(1)
        self.post_row_widget.setVisible(False)
        root.addWidget(self.post_row_widget)

        # 8. Footer
        footer = QLabel("Local processing · Original files preserved · Double-click any row for details")
        footer.setObjectName("MutedLabel")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(footer)

        # Set subtle icons if available
        for btn, icon_name in [
            (self.settings_btn, "settings"),
            (self.select_files_btn, "file"),
            (self.select_folder_btn, "folder"),
        ]:
            p = get_icon_path(icon_name)
            if p.is_file():
                btn.setIcon(QIcon(str(p)))

    def _apply_theme(self) -> None:
        self.theme_tokens = resolve_theme(self.settings.theme)
        self.setStyleSheet(build_qss(self.theme_tokens))
        self.queue_model.set_theme(self.theme_tokens)
        is_dark = self.theme_tokens.name == "dark"
        self.theme_btn.setText("Light" if is_dark else "Dark")
        p = get_icon_path("sun" if is_dark else "moon")
        if p.is_file():
            self.theme_btn.setIcon(QIcon(str(p)))

    def _toggle_theme(self) -> None:
        self.settings.theme = "light" if self.theme_tokens.name == "dark" else "dark"
        save_settings(self.settings)
        self._apply_theme()

    def _toggle_advanced(self) -> None:
        visible = not self.adv_panel.isVisible()
        self.adv_panel.setVisible(visible)
        self.adv_toggle_btn.setText("Advanced options ▾" if visible else "Advanced options ▸")

    def _format_output_label(self) -> str:
        if self.settings.output_mode == "custom" and self.settings.output_custom_dir:
            return f"Output: {self.settings.output_custom_dir}"
        return f"Output: '{self.settings.output_subfolder}' folder next to each original file"

    def _build_active_policy(self) -> CleaningPolicy:
        any_adv = (
            self.opt_custom_props.isChecked()
            or self.opt_thumbnails.isChecked()
            or self.opt_cover_art.isChecked()
        )
        policy = default_safe_policy(self.settings)
        policy.mode = "advanced" if any_adv else "safe"
        policy.remove_custom_properties = self.opt_custom_props.isChecked()
        policy.remove_thumbnails = self.opt_thumbnails.isChecked()
        policy.remove_cover_art = self.opt_cover_art.isChecked()
        policy.copy_when_no_removable = self.opt_copy_clean.isChecked()
        return policy

    def _pick_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Select files to inspect and clean")
        if files:
            self.add_paths([Path(f) for f in files])

    def _pick_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select folder to scan")
        if folder:
            self.add_paths([Path(folder)])

    def _change_output_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if folder:
            self.settings.output_mode = "custom"
            self.settings.output_custom_dir = folder
            save_settings(self.settings)
            self.output_lbl.setText(self._format_output_label())

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec():
            self.settings = dlg.settings
            self.pipeline.settings = self.settings
            save_settings(self.settings)
            self._apply_theme()
            self.output_lbl.setText(self._format_output_label())
            self.opt_copy_clean.setChecked(self.settings.copy_when_no_removable)

    def add_paths(self, paths: list[Path]) -> None:
        if self._is_busy:
            QMessageBox.information(self, __app_name__, "Please wait for the current operation to finish or cancel it first.")
            return
        custom_dir = Path(self.settings.output_custom_dir) if self.settings.output_custom_dir else None
        collected, warnings = collect_input_files(
            paths,
            recursive=self.settings.recursive_folder_scan,
            max_files=self.settings.max_queue_files,
            ignore_output_subfolder=self.settings.output_subfolder,
            ignore_custom_dir=custom_dir,
        )
        if warnings:
            self.status_banner.setText(" · ".join(warnings[:3]))
            self.status_banner.setVisible(True)

        added_rows = self.queue_model.add_files(collected)
        self._refresh_queue_visibility()
        if added_rows:
            jobs = [(r, self.queue_model.get_item(r).input_path) for r in added_rows if self.queue_model.get_item(r)]
            self._start_scan(jobs)

    def _refresh_queue_visibility(self) -> None:
        count = self.queue_model.rowCount()
        has_files = count > 0
        self.queue_container.setVisible(has_files)
        self.inspect_btn.setVisible(has_files)
        self.files_count_lbl.setText(f"Files ({count})")
        self.clean_btn.setEnabled((not self._is_busy) and self.queue_model.has_cleanable_files())
        self.retry_failed_btn.setEnabled((not self._is_busy) and self.queue_model.has_failed_files())

    def _start_scan(self, jobs: list[tuple[int, Path]]) -> None:
        self._set_busy(True)
        self.overall_progress.setRange(0, len(jobs))
        self.overall_progress.setValue(0)
        self.overall_progress.setVisible(True)

        policy = self._build_active_policy()
        self._scan_thread = QThread(self)
        self._scan_worker = ScanWorker(self.pipeline, jobs, policy)
        self._scan_worker.moveToThread(self._scan_thread)

        self._scan_thread.started.connect(self._scan_worker.run)
        self._scan_worker.item_scanned.connect(self._on_item_scanned)
        self._scan_worker.progress_changed.connect(self._on_batch_progress)
        self._scan_worker.finished.connect(self._on_scan_finished)
        self._scan_worker.finished.connect(self._scan_thread.quit)
        self._scan_thread.start()

    def _on_item_scanned(self, row: int, result: FileResult) -> None:
        self.queue_model.update_result(row, result)

    def _on_batch_progress(self, completed: int, total: int) -> None:
        self.overall_progress.setRange(0, max(1, total))
        self.overall_progress.setValue(completed)

    def _on_scan_finished(self) -> None:
        self._set_busy(False)
        self.overall_progress.setVisible(False)
        self._refresh_queue_visibility()

    def _start_clean(self, _checked: bool = False, *, only_rows: list[int] | None = None) -> None:
        jobs: list[tuple[int, Path, Path | None, FileResult]] = []
        for idx, item in enumerate(self.queue_model.items()):
            if only_rows is not None and idx not in only_rows:
                continue
            if item.result.status in (FileStatus.READY, FileStatus.FAILED, FileStatus.CANCELLED):
                jobs.append((idx, item.input_path, item.input_root, item.result))
        if not jobs:
            return

        self._set_busy(True)
        self.overall_progress.setRange(0, len(jobs))
        self.overall_progress.setValue(0)
        self.overall_progress.setVisible(True)

        policy = self._build_active_policy()
        self._clean_thread = QThread(self)
        self._clean_worker = CleanWorker(self.pipeline, self.settings, jobs, policy)
        self._clean_worker.moveToThread(self._clean_thread)

        self._clean_thread.started.connect(self._clean_worker.run)
        self._clean_worker.item_progress.connect(self.queue_model.update_progress)
        self._clean_worker.item_finished.connect(self._on_item_cleaned)
        self._clean_worker.batch_progress.connect(self._on_batch_progress)
        self._clean_worker.finished.connect(self._on_clean_finished)
        self._clean_worker.finished.connect(self._clean_thread.quit)
        self._clean_thread.start()

    def _on_item_cleaned(self, row: int, result: FileResult) -> None:
        self.queue_model.update_result(row, result)
        if result.output_path:
            self._last_output_dir = result.output_path.parent

    def _on_clean_finished(self) -> None:
        self._set_busy(False)
        self.overall_progress.setVisible(False)
        self.post_row_widget.setVisible(True)
        self._refresh_queue_visibility()

    def _cancel_jobs(self) -> None:
        if self._scan_worker:
            self._scan_worker.cancel()
        if self._clean_worker:
            self._clean_worker.cancel()
        self.cancel_btn.setEnabled(False)

    def _set_busy(self, busy: bool) -> None:
        self._is_busy = busy
        self.clean_btn.setEnabled((not busy) and self.queue_model.has_cleanable_files())
        self.cancel_btn.setVisible(busy)
        self.cancel_btn.setEnabled(busy)
        self.select_files_btn.setEnabled(not busy)
        self.select_folder_btn.setEnabled(not busy)
        self.add_more_btn.setEnabled(not busy)
        self.clear_list_btn.setEnabled(not busy)
        self.remove_sel_btn.setEnabled(not busy)

    def _remove_selected(self) -> None:
        sel = self.table_view.selectionModel().selectedRows()
        if sel:
            self.queue_model.remove_rows_by_indices([idx.row() for idx in sel])
            self._refresh_queue_visibility()

    def _clear_list(self) -> None:
        self.queue_model.clear_all()
        self.post_row_widget.setVisible(False)
        self._refresh_queue_visibility()

    def _clear_completed(self) -> None:
        self.queue_model.clear_completed()
        self._refresh_queue_visibility()

    def _retry_failed(self) -> None:
        rows = [
            i
            for i, it in enumerate(self.queue_model.items())
            if it.result.status in (FileStatus.FAILED, FileStatus.CANCELLED)
        ]
        if rows:
            self._start_clean(only_rows=rows)

    def _open_row_details(self, index) -> None:
        item = self.queue_model.get_item(index.row())
        if item:
            dlg = DetailDialog(item.result, self)
            dlg.exec()

    def _inspect_selected(self) -> None:
        sel = self.table_view.selectionModel().selectedRows()
        if not sel:
            QMessageBox.information(self, __app_name__, "Select a file row to inspect its metadata details.")
            return
        self._open_row_details(sel[0])

    def _open_output_folder(self) -> None:
        target = self._last_output_dir
        if target is None and self.settings.output_mode == "custom" and self.settings.output_custom_dir:
            target = Path(self.settings.output_custom_dir)
        if target and target.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
        else:
            QMessageBox.information(self, __app_name__, "No output folder has been created yet.")

    def _export_report(self) -> None:
        results = [it.result for it in self.queue_model.items()]
        if not results:
            return
        dest_str, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export Report (Summary without raw values)",
            "metadata_cleaner_report.json",
            "JSON Report (*.json);;CSV Report (*.csv);;Static HTML Report (*.html)",
        )
        if not dest_str:
            return
        dest = Path(dest_str)
        ext = dest.suffix.lower()
        if ext == ".csv" or "CSV" in selected_filter:
            export_report_csv(results, dest, include_values=False)
        elif ext == ".html" or "HTML" in selected_filter:
            export_report_html(results, dest, include_values=False)
        else:
            export_report_json(results, dest, include_values=False)
        QMessageBox.information(
            self,
            __app_name__,
            f"Summary report saved to:\n{dest}\n\n(Raw original metadata values are omitted by default.)",
        )

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.add_paths(paths)
            event.acceptProposedAction()


def launch_gui() -> int:
    # High-DPI awareness for Windows 100%-200% scaling
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    win = MainWindow()
    win.show()
    return app.exec()
