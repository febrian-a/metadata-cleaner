"""Ultra-clean monochrome Light/Dark/System QSS themes.

Follows exact palette:
- Light: bg #FAFAFA, surface #FFFFFF, text #171717, muted #737373, border #E5E5E5, primary #171717
- Dark:  bg #111111, surface #191919, text #F5F5F5, muted #A3A3A3, border #303030, primary #F5F5F5
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication


@dataclass(frozen=True)
class ThemeTokens:
    name: str
    bg: str
    surface: str
    surface_alt: str
    text: str
    muted: str
    border: str
    primary_bg: str
    primary_fg: str
    primary_hover: str
    secondary_hover: str
    success: str
    warning: str
    error: str


LIGHT_THEME = ThemeTokens(
    name="light",
    bg="#FAFAFA",
    surface="#FFFFFF",
    surface_alt="#F4F4F5",
    text="#171717",
    muted="#737373",
    border="#E5E5E5",
    primary_bg="#171717",
    primary_fg="#FFFFFF",
    primary_hover="#2D2D2D",
    secondary_hover="#F0F0F0",
    success="#15803D",
    warning="#B45309",
    error="#B91C1C",
)

DARK_THEME = ThemeTokens(
    name="dark",
    bg="#111111",
    surface="#191919",
    surface_alt="#222222",
    text="#F5F5F5",
    muted="#A3A3A3",
    border="#303030",
    primary_bg="#F5F5F5",
    primary_fg="#111111",
    primary_hover="#D4D4D4",
    secondary_hover="#262626",
    success="#4ADE80",
    warning="#FBBF24",
    error="#F87171",
)


def resolve_theme(mode: str) -> ThemeTokens:
    if mode == "dark":
        return DARK_THEME
    if mode == "system":
        try:
            scheme = QGuiApplication.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return DARK_THEME
        except Exception:
            pass
    return LIGHT_THEME


def build_qss(t: ThemeTokens) -> str:
    return f"""
QMainWindow, QDialog {{
    background-color: {t.bg};
    color: {t.text};
    font-family: "Segoe UI", "Inter", system-ui, sans-serif;
    font-size: 13px;
}}

QWidget {{
    color: {t.text};
}}

QLabel#HeroTitle {{
    font-size: 24px;
    font-weight: 600;
    color: {t.text};
}}

QLabel#HeroSubtitle {{
    font-size: 14px;
    color: {t.muted};
}}

QLabel#MutedLabel {{
    font-size: 12px;
    color: {t.muted};
}}

QLabel#SectionTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {t.text};
}}

QFrame#DropZone {{
    background-color: {t.surface};
    border: 1.5px dashed {t.border};
    border-radius: 12px;
}}

QFrame#DropZone[dragActive="true"] {{
    border: 1.5px dashed {t.primary_bg};
    background-color: {t.surface_alt};
}}

QFrame#Card {{
    background-color: {t.surface};
    border: 1px solid {t.border};
    border-radius: 10px;
}}

QPushButton {{
    background-color: {t.surface};
    color: {t.text};
    border: 1px solid {t.border};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {t.secondary_hover};
}}

QPushButton:disabled {{
    color: {t.muted};
    opacity: 0.6;
}}

QPushButton#PrimaryButton {{
    background-color: {t.primary_bg};
    color: {t.primary_fg};
    border: 1px solid {t.primary_bg};
    font-weight: 600;
    padding: 8px 18px;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {t.primary_hover};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: {t.border};
    border-color: {t.border};
    color: {t.muted};
}}

QPushButton#GhostButton {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {t.muted};
    padding: 6px 10px;
}}

QPushButton#GhostButton:hover {{
    background-color: {t.secondary_hover};
    color: {t.text};
}}

QTableView, QTableWidget {{
    background-color: {t.surface};
    border: 1px solid {t.border};
    border-radius: 10px;
    gridline-color: {t.border};
    selection-background-color: {t.surface_alt};
    selection-color: {t.text};
    outline: none;
}}

QHeaderView::section {{
    background-color: {t.surface_alt};
    color: {t.muted};
    border: none;
    border-bottom: 1px solid {t.border};
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 600;
    text-align: left;
}}

QProgressBar {{
    background-color: {t.surface_alt};
    border: 1px solid {t.border};
    border-radius: 5px;
    text-align: center;
    height: 10px;
    font-size: 11px;
}}

QProgressBar::chunk {{
    background-color: {t.primary_bg};
    border-radius: 4px;
}}

QCheckBox {{
    spacing: 8px;
    color: {t.text};
}}

QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
    background-color: {t.surface};
    color: {t.text};
    border: 1px solid {t.border};
    border-radius: 8px;
    padding: 6px 10px;
}}

QTabWidget::pane {{
    border: 1px solid {t.border};
    border-radius: 8px;
    background-color: {t.surface};
}}

QTabBar::tab {{
    background-color: transparent;
    color: {t.muted};
    padding: 8px 14px;
    border-bottom: 2px solid transparent;
}}

QTabBar::tab:selected {{
    color: {t.text};
    border-bottom: 2px solid {t.primary_bg};
    font-weight: 600;
}}

QPlainTextEdit, QTextBrowser {{
    background-color: {t.surface};
    color: {t.text};
    border: 1px solid {t.border};
    border-radius: 8px;
    padding: 8px;
}}
"""
