"""FluxMine design system: Dark/Light QSS themes & reusable PySide6 components.

Matches ``UI-fluxmine`` (dark obsidian ``#0C0D0E`` / ``#16181A`` with electric
lime ``#C2FF3D`` & emerald ``#55DB8A`` accents, plus full Light Mode support)
and implements the 4 reusable feedback elements in native PySide6:
- ``ProcessProgress`` (determinate 0-100% or pulsing indeterminate card)
- ``InlineLoader`` (compact pill with smooth animated rotating spinner)
- ``StatusToast`` & ``ToastManager`` (success, error, warning, info alerts)
- ``EmptyErrorState`` (dashed empty/error fallback container with CTA)

Plus FluxMine visual primitives:
- ``FluxBrandMark`` (3 skewed acid-lime bars)
- ``FluxQualityRing`` (circular conic progress gauge for Fitness/Precision/etc.)
- ``FluxToggleSwitch`` (modern pill switch matching ``UI-fluxmine``)
"""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# ---------------------------------------------------------------------------
# THEME PALETTES & QSS (Dark Default + Light Mode)
# ---------------------------------------------------------------------------

FLUX_THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "name": "dark",
        "bg": "#0C0D0E",
        "sidebar": "#101112",
        "header": "#111213",
        "surface": "#16181A",
        "surface_alt": "#181A1C",
        "surface_hi": "#1E2124",
        "inset": "#0E1012",
        "border": "#26292D",
        "border_strong": "#33373C",
        "text": "#F4F5F5",
        "text_secondary": "#C8CBCD",
        "text_muted": "#8E9299",
        "text_subtle": "#646970",
        "accent": "#C2FF3D",
        "accent_text": "#0C0D0E",
        "accent_soft": "#253018",
        "emerald": "#55DB8A",
        "emerald_soft": "#162A20",
        "danger": "#F87171",
        "danger_soft": "#2B1719",
        "warning": "#FBBF24",
        "warning_soft": "#2C2312",
        "info": "#38BDF8",
        "info_soft": "#132430",
        "canvas": "#0C0D0E",
        "canvas_dot": "#1E2226",
    },
    "light": {
        "name": "light",
        "bg": "#F4F5F7",
        "sidebar": "#FFFFFF",
        "header": "#FFFFFF",
        "surface": "#FFFFFF",
        "surface_alt": "#F9FAFB",
        "surface_hi": "#EFF1F5",
        "inset": "#F3F4F6",
        "border": "#E2E5EA",
        "border_strong": "#CBD0D8",
        "text": "#18181B",
        "text_secondary": "#3F3F46",
        "text_muted": "#71717A",
        "text_subtle": "#9CA3AF",
        "accent": "#059669",
        "accent_text": "#FFFFFF",
        "accent_soft": "#D1FAE5",
        "emerald": "#059669",
        "emerald_soft": "#ECFDF5",
        "danger": "#DC2626",
        "danger_soft": "#FEF2F2",
        "warning": "#D97706",
        "warning_soft": "#FFFBEB",
        "info": "#0284C7",
        "info_soft": "#F0F9FF",
        "canvas": "#F8FAFC",
        "canvas_dot": "#DFE4EC",
    },
}

_ACTIVE_THEME = "dark"


def get_active_theme_name() -> str:
    return _ACTIVE_THEME


def get_theme_palette(theme_name: str | None = None) -> dict[str, str]:
    key = (theme_name or _ACTIVE_THEME).lower()
    return FLUX_THEMES["light" if key == "light" else "dark"]


def build_flux_qss(theme_name: str = "dark") -> str:
    """Build complete FluxMine stylesheet matching ``UI-fluxmine``."""
    p = get_theme_palette(theme_name)
    is_dark = p["name"] == "dark"
    active_nav_bg = "#C2FF3D"
    active_nav_fg = "#101300"
    btn_primary_bg = "#C2FF3D"
    btn_primary_fg = "#0C0D0E"
    btn_primary_hover = "#CEFF63" if is_dark else "#B5F32E"
    scroll_thumb = "#303438" if is_dark else "#CBD5E1"
    table_alt = "#131517" if is_dark else "#F8FAFC"
    table_sel = "#253018" if is_dark else "#DCFCE7"
    table_sel_fg = "#C2FF3D" if is_dark else "#065F46"

    return f"""
* {{
    font-family: "Inter", "Segoe UI", "Arial", sans-serif;
    font-size: 12px;
    color: {p["text"]};
}}

QMainWindow, QWidget#discoRoot, QWidget#fluxRoot {{
    background-color: {p["bg"]};
}}

QLabel {{
    background: transparent;
    color: {p["text"]};
}}

/* LEFT SIDEBAR */
QFrame#fluxSidebar {{
    background-color: {p["sidebar"]};
    border-right: 1px solid {p["border"]};
}}

QPushButton#fluxDatasetCard {{
    background-color: {p["surface_alt"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 10px;
    text-align: left;
    padding: 8px 10px;
    color: {p["text"]};
}}
QPushButton#fluxDatasetCard:hover {{
    border-color: {p["accent"]};
    background-color: {p["surface_hi"]};
}}

QPushButton#fluxNavBtn {{
    background: transparent;
    color: {p["text_muted"]};
    border: none;
    border-radius: 9px;
    padding: 8px 12px;
    text-align: left;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#fluxNavBtn:hover {{
    background-color: {p["surface_hi"]};
    color: {p["text"]};
}}
QPushButton#fluxNavBtn:checked {{
    background-color: {active_nav_bg};
    color: {active_nav_fg};
    font-weight: 700;
}}

/* TOP HEADER */
QFrame#discoHeader, QFrame#fluxHeader {{
    background-color: {p["header"]};
    border-bottom: 1px solid {p["border"]};
}}

QFrame#discoSubBar {{
    background-color: {p["header"]};
    border-bottom: 1px solid {p["border"]};
}}

QFrame#discoWhitePanel, QFrame#fluxCard {{
    background-color: {p["surface"]};
    border: 1px solid {p["border"]};
    border-radius: 12px;
}}

QFrame#discoSideControlPanel, QFrame#fluxInspector {{
    background-color: {p["sidebar"]};
    border-left: 1px solid {p["border"]};
}}

QFrame#datasetSelectorBox {{
    background-color: {p["surface_alt"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 8px;
}}

/* BUTTONS */
QPushButton#toolbarBtn {{
    background-color: {p["surface_hi"]};
    color: {p["text_secondary"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 600;
}}
QPushButton#toolbarBtn:hover {{
    background-color: {p["surface_alt"]};
    border-color: {p["accent"]};
    color: {p["text"]};
}}
QPushButton#toolbarBtn:pressed {{
    background-color: {p["inset"]};
}}
QPushButton#toolbarBtn:disabled {{
    color: {p["text_subtle"]};
    background-color: {p["inset"]};
    border-color: {p["border"]};
}}

QPushButton#primaryActionBtn {{
    background-color: {btn_primary_bg};
    color: {btn_primary_fg};
    border: 1px solid {btn_primary_bg};
    border-radius: 8px;
    padding: 6px 14px;
    font-weight: 700;
}}
QPushButton#primaryActionBtn:hover {{
    background-color: {btn_primary_hover};
}}
QPushButton#primaryActionBtn:disabled {{
    background-color: {p["surface_hi"]};
    color: {p["text_subtle"]};
    border-color: {p["border"]};
}}

QPushButton#discoTab {{
    background: transparent;
    color: {p["text_muted"]};
    border: none;
    border-radius: 8px;
    padding: 7px 12px;
    font-weight: 600;
}}
QPushButton#discoTab:hover {{
    background-color: {p["surface_hi"]};
    color: {p["text"]};
}}
QPushButton#discoTab:checked {{
    background-color: {active_nav_bg};
    color: {active_nav_fg};
    font-weight: 700;
}}

QPushButton#metricPill {{
    background-color: {p["inset"]};
    color: {p["text_muted"]};
    border: 1px solid {p["border"]};
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#metricPill:hover {{
    background-color: {p["surface_hi"]};
    color: {p["text"]};
    border-color: {p["border_strong"]};
}}
QPushButton#metricPill:checked {{
    background-color: {active_nav_bg};
    color: {active_nav_fg};
    border-color: {active_nav_bg};
    font-weight: 700;
}}

/* SCROLL AREAS & MENUS */
QScrollArea {{
    background-color: {p["bg"]};
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background-color: {p["bg"]};
}}
QWidget#fluxTransparent {{
    background-color: transparent;
}}
QMenu {{
    background-color: {p["surface"]};
    color: {p["text"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 10px;
    padding: 5px;
}}
QMenu::item {{
    padding: 7px 14px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background-color: {p["surface_hi"]};
    color: {p["accent"]};
}}
QMenu::separator {{
    height: 1px;
    background: {p["border"]};
    margin: 4px 8px;
}}

/* SEGMENTED PILL TOGGLES (Frequency | Performance, Graph | Table, LR | TB) */
QPushButton#segLeft, QPushButton#segMid, QPushButton#segRight {{
    background-color: {p["inset"]};
    color: {p["text_muted"]};
    border: 1px solid {p["border_strong"]};
    padding: 5px 13px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#segLeft {{
    border-top-left-radius: 8px;
    border-bottom-left-radius: 8px;
    border-right: none;
}}
QPushButton#segMid {{
    border-radius: 0px;
    border-right: none;
}}
QPushButton#segRight {{
    border-top-right-radius: 8px;
    border-bottom-right-radius: 8px;
}}
QPushButton#segLeft:checked, QPushButton#segMid:checked, QPushButton#segRight:checked {{
    background-color: {p["surface_hi"]};
    color: {p["accent"]};
    border-color: {p["accent"]};
    font-weight: 700;
}}

/* INPUTS & COMBOS */
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QPlainTextEdit {{
    background-color: {p["inset"]};
    color: {p["text"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 8px;
    padding: 5px 9px;
    selection-background-color: {active_nav_bg};
    selection-color: {active_nav_fg};
}}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {{
    border-color: {p["accent"]};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: {p["surface"]};
    color: {p["text"]};
    border: 1px solid {p["border_strong"]};
    selection-background-color: {table_sel};
    selection-color: {table_sel_fg};
}}

QCheckBox {{
    spacing: 7px;
    color: {p["text_secondary"]};
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid {p["border_strong"]};
    background-color: {p["inset"]};
}}
QCheckBox::indicator:checked {{
    background-color: {p["accent"]};
    border-color: {p["accent"]};
}}

/* SLIDERS */
QSlider::groove:horizontal {{
    height: 4px;
    background: {p["border"]};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {p["accent"]};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
    background: {p["accent"]};
    border: 2px solid {p["surface"]};
}}
QSlider::groove:vertical {{
    width: 4px;
    background: {p["border"]};
    border-radius: 2px;
}}
QSlider::add-page:vertical {{
    background: {p["accent"]};
    border-radius: 2px;
}}
QSlider::handle:vertical {{
    width: 14px;
    height: 14px;
    margin: 0 -5px;
    border-radius: 7px;
    background: {p["accent"]};
    border: 2px solid {p["surface"]};
}}

/* TABLES & LISTS */
QTableView, QTableWidget, QListView, QListWidget {{
    background-color: {p["surface"]};
    alternate-background-color: {table_alt};
    color: {p["text"]};
    border: 1px solid {p["border"]};
    border-radius: 10px;
    gridline-color: {p["border"]};
    selection-background-color: {table_sel};
    selection-color: {table_sel_fg};
    outline: none;
}}
QHeaderView::section {{
    background-color: {p["surface_alt"]};
    color: {p["text_muted"]};
    border: none;
    border-bottom: 1px solid {p["border"]};
    border-right: 1px solid {p["border"]};
    padding: 6px 10px;
    font-size: 10px;
    font-weight: 700;
}}
QTableCornerButton::section {{
    background-color: {p["surface_alt"]};
    border: none;
    border-right: 1px solid {p["border"]};
    border-bottom: 1px solid {p["border"]};
}}

/* PROGRESS BAR */
QProgressBar {{
    background-color: {p["border"]};
    border: none;
    border-radius: 4px;
    max-height: 8px;
}}
QProgressBar::chunk {{
    background-color: {p["accent"]};
    border-radius: 4px;
}}

/* SCROLLBARS */
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {scroll_thumb};
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {scroll_thumb};
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

/* SPLITTER */
QSplitter::handle {{
    background-color: {p["border"]};
}}
QSplitter::handle:horizontal {{
    width: 1px;
}}
QSplitter::handle:vertical {{
    height: 1px;
}}

/* FOOTER */
QFrame#discoFooter {{
    background-color: {p["sidebar"]};
    border-top: 1px solid {p["border"]};
}}
QPushButton#footerBtn {{
    background-color: {p["surface_hi"]};
    color: {p["text_secondary"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#footerBtn:hover {{
    border-color: {p["accent"]};
    color: {p["text"]};
}}

/* MESSAGE BOXES & DIALOGS */
QDialog, QMessageBox {{
    background-color: {p["surface"]};
    color: {p["text"]};
}}
"""


def set_active_theme(theme_name: str, app: QApplication | None = None) -> str:
    """Switch active FluxMine theme globally (``'dark'`` or ``'light'``)."""
    global _ACTIVE_THEME
    _ACTIVE_THEME = "light" if str(theme_name).lower() == "light" else "dark"
    qss = build_flux_qss(_ACTIVE_THEME)
    target_app = app or QApplication.instance()
    if isinstance(target_app, QApplication):
        target_app.setStyleSheet(qss)
    return qss


# ---------------------------------------------------------------------------
# FLUXMINE VECTOR ICONS (EXACT SVG PATHS FROM UI-FLUXMINE)
# ---------------------------------------------------------------------------

_FLUX_ICON_SVG_PATHS: dict[str, str] = {
    "animation": (
        '<path d="M5 12a7 7 0 0 1 12-4.9"/>'
        '<path d="M17 3v4h-4M19 12a7 7 0 0 1-12 4.9"/>'
        '<path d="M7 21v-4h4"/>'
    ),
    "arrow": '<path d="m9 18 6-6-6-6"/>',
    "cases": (
        '<rect x="3" y="4" width="18" height="5" rx="2"/>'
        '<rect x="3" y="15" width="18" height="5" rx="2"/>'
    ),
    "chevron": '<path d="m8 10 4 4 4-4"/>',
    "copy": (
        '<rect x="8" y="8" width="11" height="11" rx="2"/>'
        '<path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>'
    ),
    "export": (
        '<path d="M12 3v12m0-12-4 4m4-4 4 4"/>'
        '<path d="M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/>'
    ),
    "filter": '<path d="M4 5h16l-6 7v5l-4 2v-7Z"/>',
    "fit": '<path d="M8 3H3v5M16 3h5v5M8 21H3v-5M16 21h5v-5"/>',
    "map": (
        '<circle cx="7" cy="6" r="2"/>'
        '<circle cx="17" cy="18" r="2"/>'
        '<path d="M8.5 7.5 15.5 16M17 6h.01M7 18h.01"/>'
    ),
    "minus": '<path d="M5 12h14"/>',
    "moon": '<path d="M20 15.3A8 8 0 1 1 8.7 4a6.5 6.5 0 0 0 11.3 11.3Z"/>',
    "net": (
        '<circle cx="12" cy="5" r="2"/>'
        '<circle cx="6" cy="18" r="2"/>'
        '<circle cx="18" cy="18" r="2"/>'
        '<path d="m11 7-4 9m6-9 4 9M8 18h8"/>'
    ),
    "play": '<path d="m9 7 8 5-8 5Z" fill="currentColor"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="m16 16 4 4"/>',
    "settings": (
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1-2.9 2.9-.1-.1a1.6 1.6 0 0 0-1.8-.3 '
        '1.6 1.6 0 0 0-1 1.5V21h-4v-.1a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1-2.9-2.9.1-.1'
        'a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3v-4h.1a1.6 1.6 0 0 0 1.5-1 '
        '1.6 1.6 0 0 0-.3-1.8l-.1-.1 2.9-2.9.1.1a1.6 1.6 0 0 0 1.8.3 1.6 1.6 0 0 0 1-1.5V3h4v.1'
        'a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1 2.9 2.9-.1.1a1.6 1.6 0 0 0-.3 1.8 '
        '1.6 1.6 0 0 0 1.5 1h.1v4h-.1a1.6 1.6 0 0 0-1.5 1Z"/>'
    ),
    "stats": '<path d="M4 20V10m6 10V4m6 16v-7m4 7H2"/>',
}


def make_flux_pixmap(name: str, color: str = "#9EA3AA", size: int = 16) -> QPixmap:
    """Render a crisp 2x Hi-DPI vector pixmap matching ``UI-fluxmine`` SVG icons."""
    body = _FLUX_ICON_SVG_PATHS.get(name, _FLUX_ICON_SVG_PATHS["stats"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    ).replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    renderer.render(painter, QRectF(0, 0, size * dpr, size * dpr))
    painter.end()
    pm.setDevicePixelRatio(float(dpr))
    return pm


def make_flux_icon(
    name: str,
    color: str = "#9EA3AA",
    active_color: str | None = None,
    size: int = 16,
) -> QIcon:
    """Return a QIcon with crisp Normal and Active/On states for sidebar buttons."""
    icon = QIcon()
    icon.addPixmap(make_flux_pixmap(name, color, size), QIcon.Mode.Normal, QIcon.State.Off)
    if active_color:
        active_pm = make_flux_pixmap(name, active_color, size)
        icon.addPixmap(active_pm, QIcon.Mode.Normal, QIcon.State.On)
        icon.addPixmap(active_pm, QIcon.Mode.Active, QIcon.State.On)
    return icon


class FluxThemePreviewCard(QPushButton):
    """Visual wireframe preview card matching ``UI-fluxmine`` Settings ThemeCard."""

    def __init__(
        self,
        label: str,
        mode: str = "dark",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._label = label
        self._mode = mode  # "dark" | "light" | "system"
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(114)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        checked = self.isChecked()
        hovered = self.underMouse()

        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        border_col = (
            QColor(pal["accent"])
            if checked
            else (QColor(pal["border_strong"]) if hovered else QColor(pal["border"]))
        )
        bg_col = QColor(pal["accent_soft"]) if (checked and pal["name"] == "dark") else QColor(pal["inset"])
        if checked and pal["name"] == "dark":
            bg_col = QColor("#151910")
        elif checked and pal["name"] == "light":
            bg_col = QColor("#ECFDF5")

        p.setPen(QPen(border_col, 1.6 if checked else 1.0))
        p.setBrush(bg_col)
        p.drawRoundedRect(rect, 11.0, 11.0)

        # Mini wireframe preview box (top 68px)
        prev = QRectF(10.0, 10.0, self.width() - 20.0, 62.0)
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(prev, 7.0, 7.0)
        p.setClipPath(clip)

        if self._mode == "dark":
            p.fillRect(prev, QColor("#111315"))
            self._paint_wireframe(p, prev, "#1A1D20", "#22262A", "#2C3035")
        elif self._mode == "light":
            p.fillRect(prev, QColor("#F3F4F6"))
            self._paint_wireframe(p, prev, "#FFFFFF", "#FFFFFF", "#E2E5EA")
        else:
            # Diagonal split (dark left, light right) matching UI-fluxmine System Default
            p.fillRect(prev, QColor("#111315"))
            tri = QPainterPath()
            tri.moveTo(prev.left() + prev.width() * 0.58, prev.top())
            tri.lineTo(prev.right(), prev.top())
            tri.lineTo(prev.right(), prev.bottom())
            tri.lineTo(prev.left() + prev.width() * 0.34, prev.bottom())
            tri.closeSubpath()
            p.fillPath(tri, QColor("#F3F4F6"))
            self._paint_wireframe(p, prev, "#1C1F23", "#1F2327", "#2F343A")

        p.restore()
        p.setPen(QPen(QColor(pal["border_strong"]), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(prev, 7.0, 7.0)

        # Bottom label + radio/check circle
        cy = self.height() - 19.0
        cx = 20.0
        if checked:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal["accent"]))
            p.drawEllipse(QPointF(cx, cy), 7.0, 7.0)
            p.setPen(QColor(pal["accent_text"]))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            p.drawText(QRectF(cx - 7, cy - 7, 14, 14), int(Qt.AlignmentFlag.AlignCenter), "✓")
        else:
            p.setPen(QPen(QColor(pal["border_strong"]), 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 6.5, 6.5)

        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold if checked else QFont.Weight.DemiBold))
        p.setPen(QColor(pal["text"]) if checked else QColor(pal["text_muted"]))
        p.drawText(
            QRectF(34.0, cy - 10.0, self.width() - 44.0, 20.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._label,
        )

    @staticmethod
    def _paint_wireframe(
        p: QPainter,
        r: QRectF,
        sb: str,
        card: str,
        stroke: str,
    ) -> None:
        pad = 6.0
        sb_w = r.width() * 0.24
        p.setPen(QPen(QColor(stroke), 0.9))
        p.setBrush(QColor(sb))
        p.drawRoundedRect(QRectF(r.left() + pad, r.top() + pad, sb_w, r.height() - 2 * pad), 4.0, 4.0)

        mx = r.left() + pad + sb_w + 5.0
        mw = r.right() - pad - mx
        p.setBrush(QColor(card))
        p.drawRoundedRect(QRectF(mx, r.top() + pad, mw, 16.0), 3.5, 3.5)
        half = (mw - 4.0) / 2.0
        bh = r.height() - 2 * pad - 21.0
        p.drawRoundedRect(QRectF(mx, r.top() + pad + 21.0, half, bh), 3.5, 3.5)
        p.drawRoundedRect(QRectF(mx + half + 4.0, r.top() + pad + 21.0, half, bh), 3.5, 3.5)


class FluxErrorModal(QDialog):
    """Sleek FluxMine modal dialog for behind-the-scenes validation & engine errors."""

    def __init__(
        self,
        title: str,
        description: str,
        details: list[str] | None = None,
        *,
        button_label: str = "Understand & Fix",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setMaximumWidth(500)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowCloseButtonHint
        )

        pal = get_theme_palette()
        self.setStyleSheet(
            f"QDialog {{ background-color: {pal['surface']}; border: 1px solid {pal['border_strong']}; }}"
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        badge = QLabel("!")
        badge.setFixedSize(36, 36)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            f"background: {pal['danger_soft']}; color: {pal['danger']}; "
            f"border: 1px solid {pal['danger']}; border-radius: 10px; "
            "font-size: 16px; font-weight: 800;"
        )
        hdr.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)

        t_col = QVBoxLayout()
        t_col.setSpacing(3)
        lbl_t = QLabel(title)
        lbl_t.setWordWrap(True)
        lbl_t.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {pal['text']};")
        lbl_d = QLabel(description)
        lbl_d.setWordWrap(True)
        lbl_d.setStyleSheet(f"font-size: 12px; color: {pal['text_muted']};")
        t_col.addWidget(lbl_t)
        t_col.addWidget(lbl_d)
        hdr.addLayout(t_col, 1)
        lay.addLayout(hdr)

        if details:
            box = QFrame(self)
            box.setStyleSheet(
                f"QFrame {{ background: {pal['inset']}; border: 1px solid {pal['border']}; border-radius: 10px; }}"
            )
            b_lay = QVBoxLayout(box)
            b_lay.setContentsMargins(14, 10, 14, 10)
            b_lay.setSpacing(5)
            for item in details:
                row = QLabel(f"•  {item}")
                row.setWordWrap(True)
                row.setStyleSheet(f"font-size: 11px; color: {pal['text_secondary']};")
                b_lay.addWidget(row)
            lay.addWidget(box)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_ok = QPushButton(button_label)
        btn_ok.setObjectName("primaryActionBtn")
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.setMinimumHeight(34)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok)
        lay.addLayout(btn_row)


# ---------------------------------------------------------------------------
# FLUXMINE VISUAL PRIMITIVES
# ---------------------------------------------------------------------------

class FluxBrandMark(QWidget):
    """3 skewed electric-lime bars matching ``UI-fluxmine`` brand logo."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(26, 24)

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        pal = get_theme_palette()
        accent = QColor(pal["accent"])
        bars = [(3.0, 11.0, 0.55), (10.5, 20.0, 1.0), (18.0, 15.5, 0.80)]
        for x, h, alpha in bars:
            c = QColor(accent)
            c.setAlphaF(alpha)
            p.setBrush(c)
            path = QPainterPath()
            y_top = 22.0 - h
            skew = 2.4
            path.moveTo(x + skew, y_top)
            path.lineTo(x + 5.6 + skew, y_top)
            path.lineTo(x + 5.6, 22.0)
            path.lineTo(x, 22.0)
            path.closeSubpath()
            p.drawPath(path)


class FluxToggleSwitch(QPushButton):
    """Sleek pill toggle switch matching ``UI-fluxmine`` inspector toggles."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(bool(checked))
        self.setFixedSize(36, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        checked = self.isChecked()
        track_color = QColor(pal["accent"]) if checked else QColor(pal["border_strong"])
        knob_color = QColor("#0C0D0E") if (checked and pal["name"] == "dark") else QColor("#FFFFFF")

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track_color)
        p.drawRoundedRect(QRectF(0, 1, 36, 18), 9.0, 9.0)

        kx = 19.0 if checked else 3.0
        p.setBrush(knob_color)
        p.drawEllipse(QRectF(kx, 3.0, 14.0, 14.0))


class FluxQualityRing(QWidget):
    """Circular conic progress ring for Fitness / Precision / Generalization / Simplicity."""

    def __init__(
        self,
        label: str,
        color: str = "#55DB8A",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._label = label
        self._color = color
        self._score: float | None = None
        self._display = "—"
        self._reason: str | None = None
        self.setMinimumSize(124, 52)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_metric(
        self,
        value: float | None,
        display: str,
        reason: str | None = None,
    ) -> None:
        self._score = None if value is None else max(0.0, min(1.0, float(value)))
        self._display = str(display)
        self._reason = reason
        if reason:
            self.setToolTip(f"{self._label}: {self._display}\n{reason}")
        else:
            self.setToolTip(f"{self._label}: {self._display}")
        self.update()

    def reset(self) -> None:
        self.set_metric(None, "—", None)

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()

        # Card container
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setPen(QPen(QColor(pal["border"]), 1.0))
        p.setBrush(QColor(pal["inset"]))
        p.drawRoundedRect(rect, 10.0, 10.0)

        # Donut ring
        cx, cy, r = 24.0, self.height() / 2.0, 14.0
        ring_rect = QRectF(cx - r, cy - r, 2.0 * r, 2.0 * r)
        p.setPen(QPen(QColor(pal["border_strong"]), 3.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(ring_rect)

        if self._score is not None:
            arc_color = QColor(self._color)
            span_deg = int(round(self._score * 360.0 * 16.0))
            pen = QPen(arc_color, 3.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(ring_rect, 90 * 16, -span_deg)
        elif self._display.upper() == "N/A":
            pen = QPen(QColor(pal["warning"]), 3.0, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawEllipse(ring_rect)

        # Labels on right of ring
        tx = 46.0
        tw = max(40.0, self.width() - tx - 8.0)
        p.setPen(QColor(pal["text_muted"]))
        p.setFont(QFont("Inter", 8))
        p.drawText(QRectF(tx, 7.0, tw, 16.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._label)

        val_color = (
            QColor(pal["warning"])
            if self._display.upper() == "N/A"
            else QColor(pal["text"])
        )
        p.setPen(val_color)
        p.setFont(QFont("Inter", 11, QFont.Weight.Bold))
        p.drawText(
            QRectF(tx, 23.0, tw, 22.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self._display,
        )


# ---------------------------------------------------------------------------
# 1. REUSABLE ELEMENT: ProcessProgress
# ---------------------------------------------------------------------------

class _ProgressTrackWidget(QWidget):
    """Animated determinate or pulsing indeterminate rounded progress bar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(8)
        self._progress: float | None = None
        self._phase: float = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(35)
        self._timer.timeout.connect(self._tick)

    def set_progress(self, progress: float | None) -> None:
        self._progress = None if progress is None else max(0.0, min(100.0, float(progress)))
        if self._progress is None and self.isVisible():
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        if self._progress is None and not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event: Any) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.035) % 1.0
        self.update()

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        w, h = float(self.width()), float(self.height())
        r = h / 2.0

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal["border"]))
        p.drawRoundedRect(QRectF(0.0, 0.0, w, h), r, r)

        fill_color = QColor(pal["accent"])
        if self._progress is not None:
            fw = w * (self._progress / 100.0)
            if fw > 1.0:
                p.setBrush(fill_color)
                p.drawRoundedRect(QRectF(0.0, 0.0, fw, h), r, r)
        else:
            seg_w = w * 0.42
            x = -seg_w + (w + seg_w) * self._phase
            p.setClipRect(QRectF(0.0, 0.0, w, h))
            p.setBrush(fill_color)
            p.drawRoundedRect(QRectF(x, 0.0, seg_w, h), r, r)


class ProcessProgress(QFrame):
    """Reusable Progress Loader card matching user's ``ProcessProgress`` spec."""

    cancelled = Signal()

    def __init__(
        self,
        title: str = "Processing...",
        subtitle: str = "",
        progress: float | None = None,
        *,
        cancellable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("fluxProgressCard")
        self.setMaximumWidth(440)
        self._build_ui(title, subtitle, cancellable)
        self.set_progress(progress)
        self.apply_theme()

    def _build_ui(self, title: str, subtitle: str, cancellable: bool) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)
        text_col = QVBoxLayout()
        text_col.setSpacing(2)

        self.lbl_title = QLabel(title)
        self.lbl_title.setStyleSheet("font-size: 13px; font-weight: 700;")
        self.lbl_subtitle = QLabel(subtitle)
        self.lbl_subtitle.setWordWrap(True)
        self.lbl_subtitle.setVisible(bool(subtitle))
        text_col.addWidget(self.lbl_title)
        text_col.addWidget(self.lbl_subtitle)
        top.addLayout(text_col, 1)

        self.btn_cancel = QPushButton("✕")
        self.btn_cancel.setFixedSize(26, 26)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setVisible(cancellable)
        self.btn_cancel.clicked.connect(self.cancelled.emit)
        top.addWidget(self.btn_cancel, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)

        self.track = _ProgressTrackWidget(self)
        root.addWidget(self.track)

        meta = QHBoxLayout()
        self.lbl_engine = QLabel("Processing in Python engine...")
        self.lbl_pct = QLabel("")
        self.lbl_pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        meta.addWidget(self.lbl_engine, 1)
        meta.addWidget(self.lbl_pct)
        self._meta_wrap = QWidget()
        self._meta_wrap.setLayout(meta)
        meta.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self._meta_wrap)

    def apply_theme(self) -> None:
        pal = get_theme_palette()
        self.setStyleSheet(
            f"QFrame#fluxProgressCard {{ background: {pal['surface']}; "
            f"border: 1px solid {pal['border']}; border-radius: 16px; }}"
        )
        self.lbl_title.setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {pal['text']};"
        )
        self.lbl_subtitle.setStyleSheet(
            f"font-size: 11px; color: {pal['text_muted']};"
        )
        self.lbl_engine.setStyleSheet(
            f"font-size: 10px; font-weight: 600; color: {pal['text_muted']};"
        )
        self.lbl_pct.setStyleSheet(
            f"font-family: Consolas, monospace; font-size: 11px; "
            f"font-weight: 700; color: {pal['accent']};"
        )
        self.btn_cancel.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; border-radius: 7px; "
            f"color: {pal['text_muted']}; font-weight: 700; }}"
            f"QPushButton:hover {{ background: {pal['surface_hi']}; color: {pal['text']}; }}"
        )

    def set_content(
        self,
        title: str | None = None,
        subtitle: str | None = None,
        progress: float | None = None,
    ) -> None:
        if title is not None:
            self.lbl_title.setText(title)
        if subtitle is not None:
            self.lbl_subtitle.setText(subtitle)
            self.lbl_subtitle.setVisible(bool(subtitle))
        self.set_progress(progress)

    def set_progress(self, progress: float | None) -> None:
        self.track.set_progress(progress)
        if progress is None:
            self.lbl_pct.setText("")
            self._meta_wrap.setVisible(True)
        else:
            clamped = max(0, min(100, int(round(progress))))
            self.lbl_pct.setText(f"{clamped}%")
            self._meta_wrap.setVisible(True)

    def stop(self) -> None:
        self.track.stop()


# ---------------------------------------------------------------------------
# 2. REUSABLE ELEMENT: InlineLoader
# ---------------------------------------------------------------------------

class _SpinnerIcon(QWidget):
    """Smooth rotating arc spinner (replaces lucide ``Loader2 animate-spin``)."""

    def __init__(self, size: int = 16, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def hideEvent(self, event: Any) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        self._angle = (self._angle + 12) % 360
        self.update()

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        r = QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0)
        p.setPen(QPen(QColor(pal["border_strong"]), 2.0))
        p.drawEllipse(r)
        pen = QPen(QColor(pal["accent"]), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, -self._angle * 16, -115 * 16)


class InlineLoader(QFrame):
    """Reusable inline / canvas loading pill matching user's ``InlineLoader``."""

    def __init__(
        self,
        label: str = "Computing model...",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("fluxInlineLoader")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 16, 8)
        lay.setSpacing(10)

        self.spinner = _SpinnerIcon(16, self)
        self.lbl_text = QLabel(label)
        lay.addWidget(self.spinner)
        lay.addWidget(self.lbl_text)
        self.apply_theme()

    def apply_theme(self) -> None:
        pal = get_theme_palette()
        self.setStyleSheet(
            f"QFrame#fluxInlineLoader {{ background: {pal['surface']}; "
            f"border: 1px solid {pal['border_strong']}; border-radius: 12px; }}"
        )
        self.lbl_text.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {pal['text_secondary']};"
        )

    def start(self, label: str | None = None) -> None:
        if label is not None:
            self.lbl_text.setText(label)
        self.apply_theme()
        self.spinner.start()
        self.show()

    def stop(self) -> None:
        self.spinner.stop()
        self.hide()


# ---------------------------------------------------------------------------
# 3. REUSABLE ELEMENT: StatusToast + ToastManager
# ---------------------------------------------------------------------------

class StatusToast(QFrame):
    """Reusable status toast/alert matching user's ``StatusToast`` spec."""

    closed = Signal()
    action_triggered = Signal()

    _ICONS = {
        "success": "✓",
        "error": "✕",
        "warning": "!",
        "info": "i",
    }

    def __init__(
        self,
        variant: str = "info",
        title: str = "",
        description: str = "",
        *,
        dismissible: bool = True,
        action_label: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("fluxStatusToast")
        self._variant = variant if variant in self._ICONS else "info"
        self.setMaximumWidth(380)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 12, 12)
        lay.setSpacing(10)

        self.lbl_icon = QLabel(self._ICONS[self._variant])
        self.lbl_icon.setFixedSize(22, 22)
        self.lbl_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_icon, 0, Qt.AlignmentFlag.AlignTop)

        body = QVBoxLayout()
        body.setSpacing(3)
        self.lbl_title = QLabel(title)
        self.lbl_title.setWordWrap(True)
        self.lbl_desc = QLabel(description)
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setVisible(bool(description))
        body.addWidget(self.lbl_title)
        body.addWidget(self.lbl_desc)

        self.btn_action = QPushButton(f"↻  {action_label}" if action_label else "")
        self.btn_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_action.setVisible(bool(action_label))
        self.btn_action.clicked.connect(self.action_triggered.emit)
        body.addWidget(self.btn_action, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addLayout(body, 1)

        self.btn_close = QPushButton("✕")
        self.btn_close.setFixedSize(22, 22)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setVisible(dismissible)
        self.btn_close.clicked.connect(self._handle_close)
        lay.addWidget(self.btn_close, 0, Qt.AlignmentFlag.AlignTop)

        self.apply_theme()

    def _handle_close(self) -> None:
        self.closed.emit()
        self.hide()

    def set_toast(
        self,
        variant: str,
        title: str,
        description: str = "",
    ) -> None:
        self._variant = variant if variant in self._ICONS else "info"
        self.lbl_icon.setText(self._ICONS[self._variant])
        self.lbl_title.setText(title)
        self.lbl_desc.setText(description)
        self.lbl_desc.setVisible(bool(description))
        self.apply_theme()

    def apply_theme(self) -> None:
        pal = get_theme_palette()
        color_map = {
            "success": (pal["accent"], pal["accent_soft"]),
            "error": (pal["danger"], pal["danger_soft"]),
            "warning": (pal["warning"], pal["warning_soft"]),
            "info": (pal["info"], pal["info_soft"]),
        }
        fg, soft = color_map[self._variant]
        self.setStyleSheet(
            f"QFrame#fluxStatusToast {{ background: {pal['surface']}; "
            f"border: 1px solid {fg}; border-radius: 14px; }}"
        )
        self.lbl_icon.setStyleSheet(
            f"background: {soft}; color: {fg}; border-radius: 11px; "
            "font-size: 11px; font-weight: 800;"
        )
        self.lbl_title.setStyleSheet(
            f"font-size: 12px; font-weight: 700; color: {pal['text']};"
        )
        self.lbl_desc.setStyleSheet(
            f"font-size: 11px; color: {pal['text_muted']};"
        )
        self.btn_action.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; padding: 2px 0; "
            f"font-size: 11px; font-weight: 700; color: {pal['accent']}; }}"
            "QPushButton:hover { text-decoration: underline; }"
        )
        self.btn_close.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; border-radius: 6px; "
            f"color: {pal['text_muted']}; font-weight: 700; }}"
            f"QPushButton:hover {{ background: {pal['surface_hi']}; color: {pal['text']}; }}"
        )


class ToastManager(QWidget):
    """Floating bottom-right toast stack overlay for ``MainWindow``."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setStyleSheet("background: transparent;")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._layout.addStretch(1)
        self._toasts: list[StatusToast] = []
        self.hide()

    def show_toast(
        self,
        variant: str,
        title: str,
        description: str = "",
        *,
        duration_ms: int = 4500,
    ) -> StatusToast:
        toast = StatusToast(variant, title, description, parent=self)
        self._toasts.append(toast)
        self._layout.addWidget(toast)
        while len(self._toasts) > 3:
            oldest = self._toasts.pop(0)
            self._remove_toast(oldest)

        toast.closed.connect(lambda t=toast: self._remove_toast(t))
        if duration_ms > 0:
            QTimer.singleShot(duration_ms, lambda t=toast: self._remove_toast(t))

        self.reposition()
        self.show()
        self.raise_()
        return toast

    def _remove_toast(self, toast: StatusToast) -> None:
        if toast in self._toasts:
            self._toasts.remove(toast)
        self._layout.removeWidget(toast)
        toast.deleteLater()
        if not self._toasts:
            self.hide()
        else:
            self.reposition()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        w = min(380, max(280, parent.width() - 40))
        self.setFixedWidth(w)
        self.adjustSize()
        h = max(60, self.sizeHint().height())
        self.resize(w, h)
        self.move(parent.width() - w - 20, parent.height() - h - 20)


# ---------------------------------------------------------------------------
# 4. REUSABLE ELEMENT: EmptyErrorState
# ---------------------------------------------------------------------------

class EmptyErrorState(QFrame):
    """Reusable dashed empty / error fallback widget matching user's spec."""

    action_clicked = Signal()

    def __init__(
        self,
        state_type: str = "empty",
        title: str = "No Data Available",
        description: str = "",
        *,
        button_label: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("fluxEmptyState")
        self._state_type = "error" if state_type == "error" else "empty"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 36, 28, 36)
        lay.setSpacing(8)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_badge = QLabel("✕" if self._state_type == "error" else "i")
        self.lbl_badge.setFixedSize(44, 44)
        self.lbl_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_badge, 0, Qt.AlignmentFlag.AlignHCenter)

        self.lbl_title = QLabel(title)
        self.lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_title)

        self.lbl_desc = QLabel(description)
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setMaximumWidth(360)
        self.lbl_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_desc, 0, Qt.AlignmentFlag.AlignHCenter)

        self.btn_cta = QPushButton(button_label or "")
        self.btn_cta.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cta.setVisible(bool(button_label))
        self.btn_cta.clicked.connect(self.action_clicked.emit)
        lay.addSpacing(6)
        lay.addWidget(self.btn_cta, 0, Qt.AlignmentFlag.AlignHCenter)

        self.apply_theme()

    def set_state(
        self,
        state_type: str,
        title: str,
        description: str,
        button_label: str | None = None,
    ) -> None:
        self._state_type = "error" if state_type == "error" else "empty"
        self.lbl_badge.setText("✕" if self._state_type == "error" else "i")
        self.lbl_title.setText(title)
        self.lbl_desc.setText(description)
        if button_label is not None:
            self.btn_cta.setText(button_label)
            self.btn_cta.setVisible(bool(button_label))
        self.apply_theme()

    def apply_theme(self) -> None:
        pal = get_theme_palette()
        is_err = self._state_type == "error"
        badge_bg = pal["danger_soft"] if is_err else pal["accent_soft"]
        badge_fg = pal["danger"] if is_err else pal["accent"]
        self.setStyleSheet(
            f"QFrame#fluxEmptyState {{ background: {pal['inset']}; "
            f"border: 1.5px dashed {pal['border_strong']}; border-radius: 16px; }}"
        )
        self.lbl_badge.setStyleSheet(
            f"background: {badge_bg}; color: {badge_fg}; border-radius: 12px; "
            "font-size: 18px; font-weight: 800;"
        )
        self.lbl_title.setStyleSheet(
            f"font-size: 14px; font-weight: 700; color: {pal['text']};"
        )
        self.lbl_desc.setStyleSheet(
            f"font-size: 12px; color: {pal['text_muted']};"
        )
        self.btn_cta.setStyleSheet(
            "QPushButton { background: #C2FF3D; color: #0C0D0E; border: none; "
            "border-radius: 10px; padding: 8px 18px; font-size: 12px; font-weight: 700; }"
            "QPushButton:hover { background: #CEFF63; }"
        )


__all__ = [
    "FLUX_THEMES",
    "EmptyErrorState",
    "FluxBrandMark",
    "FluxErrorModal",
    "FluxQualityRing",
    "FluxThemePreviewCard",
    "FluxToggleSwitch",
    "InlineLoader",
    "ProcessProgress",
    "StatusToast",
    "ToastManager",
    "build_flux_qss",
    "get_active_theme_name",
    "get_theme_palette",
    "make_flux_icon",
    "make_flux_pixmap",
    "set_active_theme",
]
