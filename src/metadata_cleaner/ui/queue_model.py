"""Model-based queue table (`QAbstractTableModel`) for responsive large-batch display."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor

from metadata_cleaner.core.models import FileResult, FileStatus
from metadata_cleaner.core.paths import canonical_path
from metadata_cleaner.ui.themes import LIGHT_THEME, ThemeTokens


def format_bytes(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    for unit in ("KB", "MB", "GB", "TB"):
        size_f = size / 1024.0
        if size_f < 1024.0 or unit == "TB":
            return f"{size_f:.1f} {unit}" if size_f < 100 else f"{size_f:.0f} {unit}"
        size = int(size_f)
    return f"{size} B"


@dataclass
class QueueItem:
    input_path: Path
    input_root: Path | None
    result: FileResult


class QueueTableModel(QAbstractTableModel):
    COLUMNS = ("File name", "Format", "Size", "Metadata", "Status", "Progress")

    def __init__(self, theme: ThemeTokens = LIGHT_THEME, parent=None) -> None:
        super().__init__(parent)
        self._items: list[QueueItem] = []
        self._seen_paths: set[Path] = set()
        self._theme = theme

    def set_theme(self, theme: ThemeTokens) -> None:
        self._theme = theme
        if self._items:
            top_left = self.index(0, 0)
            bottom_right = self.index(len(self._items) - 1, len(self.COLUMNS) - 1)
            self.dataChanged.emit(top_left, bottom_right)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self.COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._items)):
            return None

        item = self._items[index.row()]
        res = item.result
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return item.input_path.name
            if col == 1:
                if res.detection:
                    suffix = " (!)" if res.detection.extension_mismatch else ""
                    return f"{res.detection.display_name}{suffix}"
                return "Detecting..."
            if col == 2:
                return format_bytes(res.input_size)
            if col == 3:
                if res.status in (FileStatus.PENDING, FileStatus.SCANNING):
                    return "Scanning..."
                if res.status in (FileStatus.CLEANED_VERIFIED, FileStatus.PARTIAL):
                    return f"{res.diff.removed_count} removed / {res.diff.remaining_count} kept"
                return f"{res.total_detected_tags} tags ({res.removable_count} removable)"
            if col == 4:
                return res.status.value
            if col == 5:
                if res.status in (FileStatus.CLEANED_VERIFIED, FileStatus.NO_REMOVABLE_METADATA):
                    return "100%"
                if res.status == FileStatus.CLEANING:
                    return f"{res.progress}%" if res.progress >= 0 else "Working..."
                if res.status == FileStatus.SCANNING:
                    return "Scanning"
                return "-"

        if role == Qt.ItemDataRole.ToolTipRole:
            if col == 0:
                return str(item.input_path)
            if res.error_message:
                return res.error_message
            if res.warnings:
                return "\n".join(res.warnings)

        if role == Qt.ItemDataRole.ForegroundRole and col == 4:
            if res.status == FileStatus.CLEANED_VERIFIED:
                return QBrush(QColor(self._theme.success))
            if res.status in (FileStatus.PARTIAL, FileStatus.UNSUPPORTED, FileStatus.NO_REMOVABLE_METADATA):
                return QBrush(QColor(self._theme.warning))
            if res.status in (FileStatus.FAILED, FileStatus.CANCELLED):
                return QBrush(QColor(self._theme.error))

        return None

    def add_files(self, entries: list[tuple[Path, Path | None]]) -> list[int]:
        """Add deduplicated files by canonical path and return newly added row indices."""
        new_items: list[QueueItem] = []
        for fp, root in entries:
            canon = canonical_path(fp)
            if canon in self._seen_paths:
                continue
            self._seen_paths.add(canon)
            try:
                sz = fp.stat().st_size
            except OSError:
                sz = 0
            new_items.append(
                QueueItem(
                    input_path=fp,
                    input_root=root,
                    result=FileResult(input_path=fp, input_size=sz, status=FileStatus.PENDING),
                )
            )
        if not new_items:
            return []

        start_row = len(self._items)
        end_row = start_row + len(new_items) - 1
        self.beginInsertRows(QModelIndex(), start_row, end_row)
        self._items.extend(new_items)
        self.endInsertRows()
        return list(range(start_row, end_row + 1))

    def get_item(self, row: int) -> QueueItem | None:
        if 0 <= row < len(self._items):
            return self._items[row]
        return None

    def items(self) -> list[QueueItem]:
        return list(self._items)

    def update_result(self, row: int, result: FileResult) -> None:
        if 0 <= row < len(self._items):
            self._items[row].result = result
            self.dataChanged.emit(self.index(row, 0), self.index(row, len(self.COLUMNS) - 1))

    def update_progress(self, row: int, progress: int) -> None:
        if 0 <= row < len(self._items):
            self._items[row].result.progress = progress
            self.dataChanged.emit(self.index(row, 4), self.index(row, 5))

    def remove_rows_by_indices(self, rows: list[int]) -> None:
        for row in sorted(set(rows), reverse=True):
            if 0 <= row < len(self._items):
                self.beginRemoveRows(QModelIndex(), row, row)
                removed = self._items.pop(row)
                self._seen_paths.discard(canonical_path(removed.input_path))
                self.endRemoveRows()

    def clear_completed(self) -> None:
        done_statuses = {FileStatus.CLEANED_VERIFIED, FileStatus.NO_REMOVABLE_METADATA}
        rows = [i for i, it in enumerate(self._items) if it.result.status in done_statuses]
        self.remove_rows_by_indices(rows)

    def clear_all(self) -> None:
        if not self._items:
            return
        self.beginResetModel()
        self._items.clear()
        self._seen_paths.clear()
        self.endResetModel()

    def has_cleanable_files(self) -> bool:
        return any(it.result.status == FileStatus.READY for it in self._items)

    def has_failed_files(self) -> bool:
        return any(it.result.status in (FileStatus.FAILED, FileStatus.CANCELLED) for it in self._items)
