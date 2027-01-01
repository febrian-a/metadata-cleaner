"""Settings and dynamic Format Support / Engine Health dialog."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from metadata_cleaner.core.capabilities import build_capability_registry
from metadata_cleaner.core.models import AppSettings


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.settings = AppSettings.from_dict(settings.to_dict())
        self.setWindowTitle("Settings")
        self.resize(700, 500)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        tabs = QTabWidget()
        tabs.addTab(self._build_general_tab(), "General & Output")
        tabs.addTab(self._build_capabilities_tab(), "Supported Formats & Engines")
        root.addWidget(tabs, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save settings")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

    def _build_general_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["light", "dark", "system"])
        self.theme_combo.setCurrentText(self.settings.theme)
        form.addRow("Theme:", self.theme_combo)

        self.out_mode_combo = QComboBox()
        self.out_mode_combo.addItems(["subfolder", "custom"])
        self.out_mode_combo.setCurrentText(self.settings.output_mode)
        form.addRow("Output location:", self.out_mode_combo)

        self.subfolder_edit = QLineEdit(self.settings.output_subfolder)
        form.addRow("Subfolder name:", self.subfolder_edit)

        custom_row = QHBoxLayout()
        self.custom_dir_edit = QLineEdit(self.settings.output_custom_dir)
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self._browse_custom_dir)
        custom_row.addWidget(self.custom_dir_edit, 1)
        custom_row.addWidget(browse_btn)
        form.addRow("Custom output folder:", custom_row)

        self.append_suffix_cb = QCheckBox("Append filename suffix (e.g. _cleaned)")
        self.append_suffix_cb.setChecked(self.settings.append_suffix)
        form.addRow("", self.append_suffix_cb)

        self.suffix_edit = QLineEdit(self.settings.suffix)
        form.addRow("Filename suffix:", self.suffix_edit)

        self.preserve_struct_cb = QCheckBox("Preserve relative folder structure in custom output")
        self.preserve_struct_cb.setChecked(self.settings.preserve_relative_structure)
        form.addRow("", self.preserve_struct_cb)

        self.recursive_cb = QCheckBox("Scan subfolders recursively when adding folders")
        self.recursive_cb.setChecked(self.settings.recursive_folder_scan)
        form.addRow("", self.recursive_cb)

        self.sha256_cb = QCheckBox("Compute streaming SHA-256 hashes for verification")
        self.sha256_cb.setChecked(self.settings.compute_sha256)
        form.addRow("", self.sha256_cb)

        self.copy_clean_cb = QCheckBox("Still create output copy when no removable metadata is found")
        self.copy_clean_cb.setChecked(self.settings.copy_when_no_removable)
        form.addRow("", self.copy_clean_cb)

        self.max_size_spin = QDoubleSpinBox()
        self.max_size_spin.setRange(0.1, 100.0)
        self.max_size_spin.setSingleStep(1.0)
        self.max_size_spin.setSuffix(" GiB")
        self.max_size_spin.setValue(self.settings.max_file_size_gib)
        form.addRow("Max input file size:", self.max_size_spin)

        self.max_queue_spin = QSpinBox()
        self.max_queue_spin.setRange(10, 10000)
        self.max_queue_spin.setValue(self.settings.max_queue_files)
        form.addRow("Max queue size:", self.max_queue_spin)

        return w

    def _build_capabilities_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        note = QLabel("Live capability registry derived from bundled/detected runtime engines:")
        note.setObjectName("MutedLabel")
        v.addWidget(note)

        registry = build_capability_registry()
        table = QTableWidget(len(registry), 5)
        table.setHorizontalHeaderLabels(["Format", "Category", "Clean Ready", "Engine", "Known Limits"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)

        for row, cap in enumerate(registry.values()):
            table.setItem(row, 0, QTableWidgetItem(cap.display_name))
            table.setItem(row, 1, QTableWidgetItem(cap.category))
            table.setItem(row, 2, QTableWidgetItem("Yes" if cap.clean_available else "Unavailable"))
            table.setItem(row, 3, QTableWidgetItem(cap.engine_name))
            table.setItem(row, 4, QTableWidgetItem(cap.known_limits))
        v.addWidget(table, 1)
        return w

    def _browse_custom_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Custom Output Folder")
        if folder:
            self.custom_dir_edit.setText(folder)
            self.out_mode_combo.setCurrentText("custom")

    def _on_save(self) -> None:
        self.settings.theme = self.theme_combo.currentText()
        self.settings.output_mode = self.out_mode_combo.currentText()
        self.settings.output_subfolder = self.subfolder_edit.text().strip() or "Cleaned"
        self.settings.output_custom_dir = self.custom_dir_edit.text().strip()
        self.settings.append_suffix = self.append_suffix_cb.isChecked()
        self.settings.suffix = self.suffix_edit.text().strip() or "_cleaned"
        self.settings.preserve_relative_structure = self.preserve_struct_cb.isChecked()
        self.settings.recursive_folder_scan = self.recursive_cb.isChecked()
        self.settings.compute_sha256 = self.sha256_cb.isChecked()
        self.settings.copy_when_no_removable = self.copy_clean_cb.isChecked()
        self.settings.max_file_size_gib = float(self.max_size_spin.value())
        self.settings.max_queue_files = int(self.max_queue_spin.value())
        self.accept()
