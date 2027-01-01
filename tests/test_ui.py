"""Headless PySide6 GUI tests using pytest-qt against the real MetadataPipeline."""

from __future__ import annotations

from pathlib import Path

from metadata_cleaner.core.models import AppSettings, FileStatus
from metadata_cleaner.ui.detail_panel import DetailDialog
from metadata_cleaner.ui.main_window import MainWindow
from tests.fixtures.generator import FixtureBundle


def test_main_window_initial_empty_state_and_theme_toggle(qtbot) -> None:
    win = MainWindow(AppSettings(theme="light"))
    qtbot.addWidget(win)
    assert win.windowTitle() == "Metadata Cleaner"
    assert win.queue_container.isVisible() is False
    assert win.clean_btn.isEnabled() is False

    # Toggle theme Light -> Dark -> Light
    win.theme_btn.click()
    assert win.theme_tokens.name == "dark"
    win.theme_btn.click()
    assert win.theme_tokens.name == "light"


def test_main_window_scan_and_clean_flow_real_pipeline(
    qtbot,
    fixture_bundle: FixtureBundle,
    tmp_path: Path,
) -> None:
    settings = AppSettings(
        theme="light",
        output_mode="custom",
        output_custom_dir=str(tmp_path / "gui_out"),
    )
    win = MainWindow(settings)
    qtbot.addWidget(win)
    win.show()

    # Add mixed files (supported JPEG + PDF + unsupported plain ZIP)
    win.add_paths([fixture_bundle.jpeg, fixture_bundle.pdf, fixture_bundle.plain_zip])

    # Wait for background scan to finish
    qtbot.waitUntil(lambda: not win._is_busy and win.queue_model.rowCount() == 3, timeout=15000)

    assert win.queue_container.isVisible() is True
    assert win.clean_btn.isEnabled() is True

    statuses = {it.input_path.name: it.result.status for it in win.queue_model.items()}
    assert statuses[fixture_bundle.jpeg.name] == FileStatus.READY
    assert statuses[fixture_bundle.pdf.name] == FileStatus.READY
    assert statuses[fixture_bundle.plain_zip.name] == FileStatus.UNSUPPORTED

    # Trigger Clean files
    win.clean_btn.click()
    qtbot.waitUntil(lambda: not win._is_busy and win.post_row_widget.isVisible(), timeout=20000)

    after_statuses = {it.input_path.name: it.result.status for it in win.queue_model.items()}
    assert after_statuses[fixture_bundle.jpeg.name] == FileStatus.CLEANED_VERIFIED
    assert after_statuses[fixture_bundle.pdf.name] == FileStatus.CLEANED_VERIFIED
    assert after_statuses[fixture_bundle.plain_zip.name] == FileStatus.UNSUPPORTED

    # Inspect detail dialog on cleaned JPEG
    item0 = win.queue_model.get_item(0)
    assert item0 is not None
    dlg = DetailDialog(item0.result, win)
    qtbot.addWidget(dlg)
    assert "Details" in dlg.windowTitle()
