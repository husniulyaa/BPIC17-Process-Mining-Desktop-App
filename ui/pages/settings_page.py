"""FluxMine Settings screen matching ``UI-fluxmine`` Figma specification.

Exact 4-card centered layout:
- 01 Appearance & Theme (3 wireframe preview cards + Bottleneck glow toggle)
- 02 Process Mining Engine (left) + 03 Data Parsing & Locale (right)
- 04 Performance & Session Memory (Max Animation Tokens stepper/slider +
     amber-tinted Local Session Memory bar + Clear Cache & Reset Workspace)
"""

from __future__ import annotations

import os
from typing import Any

import pandas as pd
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ui.flux_components import (
    FluxThemePreviewCard,
    FluxToggleSwitch,
    get_active_theme_name,
    get_theme_palette,
    make_flux_pixmap,
)


class _MemoryBar(QFrame):
    """Slim amber progress bar for Local Session Memory card."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(6)
        self._ratio = 0.0

    def set_ratio(self, ratio: float) -> None:
        self._ratio = max(0.0, min(1.0, float(ratio)))
        self.update()

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QPainter

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        w, h = float(self.width()), float(self.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal["border_strong"]))
        p.drawRoundedRect(QRectF(0, 0, w, h), 3.0, 3.0)
        if self._ratio > 0.0:
            p.setBrush(QColor("#D97736"))
            p.drawRoundedRect(QRectF(0, 0, max(6.0, w * self._ratio), h), 3.0, 3.0)


class SettingsPage(QWidget):
    """FluxMine Settings screen matching ``UI-fluxmine`` Figma layout."""

    theme_changed = Signal(str)  # "dark" | "light"
    engine_defaults_changed = Signal(str, str, float)  # algo, orient, noise
    soundness_timeout_changed = Signal(float)  # seconds
    parsing_defaults_changed = Signal(str, str, str)  # date_fmt, delim, encoding
    glow_toggled = Signal(bool)
    reset_workspace_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self._event_df: pd.DataFrame | None = None
        self._build_ui()
        self.refresh_theme()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        canvas = QWidget()
        canvas_lay = QHBoxLayout(canvas)
        canvas_lay.setContentsMargins(32, 24, 32, 28)

        # Centered max-width container matching Figma SettingsScreen
        center = QWidget(canvas)
        center.setMaximumWidth(960)
        center.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        root = QVBoxLayout(center)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)

        # Heading row
        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        eyebrow = QLabel("WORKSPACE PREFERENCES")
        eyebrow.setObjectName("sectionLabel")
        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        sub = QLabel("Configure your local analysis environment and display preferences.")
        sub.setObjectName("pageSubtitle")
        t_col.addWidget(eyebrow)
        t_col.addWidget(title)
        t_col.addWidget(sub)
        hdr.addLayout(t_col, 1)

        self.lbl_saved = QLabel("Changes are saved automatically")
        self.lbl_saved.setObjectName("pageSubtitle")
        hdr.addWidget(self.lbl_saved, 0, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(hdr)

        # ========================================= 01. APPEARANCE & THEME
        card_theme = self._make_card(
            "01",
            "Appearance && Theme",
            "Customize how fluxmine looks on this device.",
        )
        t_lay = card_theme.layout()

        theme_row = QHBoxLayout()
        theme_row.setSpacing(12)
        self._theme_group = QButtonGroup(self)
        self._theme_group.setExclusive(True)

        self.btn_dark = FluxThemePreviewCard("Dark Mode", "dark", card_theme)
        self.btn_light = FluxThemePreviewCard("Light Mode", "light", card_theme)
        self.btn_system = FluxThemePreviewCard("System Default", "system", card_theme)
        self._theme_group.addButton(self.btn_dark, 0)
        self._theme_group.addButton(self.btn_light, 1)
        self._theme_group.addButton(self.btn_system, 2)

        self.btn_dark.clicked.connect(lambda: self._select_theme("dark"))
        self.btn_light.clicked.connect(lambda: self._select_theme("light"))
        self.btn_system.clicked.connect(lambda: self._select_theme("dark"))

        theme_row.addWidget(self.btn_dark, 1)
        theme_row.addWidget(self.btn_light, 1)
        theme_row.addWidget(self.btn_system, 1)
        t_lay.addLayout(theme_row)

        self._sep_theme = QFrame(card_theme)
        self._sep_theme.setFixedHeight(1)
        t_lay.addWidget(self._sep_theme)

        glow_row = QHBoxLayout()
        glow_txt = QVBoxLayout()
        glow_txt.setSpacing(1)
        self.lbl_glow_title = QLabel("Enable bottleneck glow effects")
        self.lbl_glow_sub = QLabel(
            "Add subtle highlights to high-frequency paths on Process Map."
        )
        self.lbl_glow_sub.setObjectName("pageSubtitle")
        glow_txt.addWidget(self.lbl_glow_title)
        glow_txt.addWidget(self.lbl_glow_sub)
        glow_row.addLayout(glow_txt, 1)
        self.chk_glow = FluxToggleSwitch(checked=True, parent=card_theme)
        self.chk_glow.toggled.connect(self.glow_toggled.emit)
        glow_row.addWidget(self.chk_glow)
        t_lay.addLayout(glow_row)

        root.addWidget(card_theme)

        # ========================================= ROW 2: 02 ENGINE | 03 LOCALE
        mid_row = QHBoxLayout()
        mid_row.setSpacing(16)

        # 02. Process Mining Engine
        card_engine = self._make_card(
            "02",
            "Process Mining Engine",
            "Python / Local execution defaults.",
        )
        e_lay = card_engine.layout()

        lbl_a = QLabel("DEFAULT PETRI NET ALGORITHM")
        lbl_a.setObjectName("sectionLabel")
        e_lay.addWidget(lbl_a)
        self.combo_default_algo = QComboBox()
        self.combo_default_algo.addItem("Inductive Miner (noise_threshold=0.0)", "inductive")
        self.combo_default_algo.addItem("Alpha Miner (Default)", "alpha")
        self.combo_default_algo.addItem("Heuristics Miner (PM4Py default)", "heuristics")
        self.combo_default_algo.currentIndexChanged.connect(self._emit_engine_defaults)
        e_lay.addWidget(self.combo_default_algo)

        lbl_o = QLabel("DEFAULT GRAPH ORIENTATION")
        lbl_o.setObjectName("sectionLabel")
        e_lay.addWidget(lbl_o)
        self.combo_default_orient = QComboBox()
        self.combo_default_orient.addItem("Left to Right (LR)", "LR")
        self.combo_default_orient.addItem("Top to Bottom (TB)", "TB")
        self.combo_default_orient.currentIndexChanged.connect(self._emit_engine_defaults)
        e_lay.addWidget(self.combo_default_orient)

        noise_hdr = QHBoxLayout()
        lbl_n = QLabel("DEFAULT NOISE THRESHOLD")
        lbl_n.setObjectName("sectionLabel")
        self.lbl_noise_val = QLabel("0.00")
        noise_hdr.addWidget(lbl_n)
        noise_hdr.addStretch(1)
        noise_hdr.addWidget(self.lbl_noise_val)
        e_lay.addLayout(noise_hdr)

        self.slider_noise = QSlider(Qt.Orientation.Horizontal)
        self.slider_noise.setRange(0, 100)
        self.slider_noise.setValue(0)
        self.slider_noise.valueChanged.connect(self._on_noise_changed)
        e_lay.addWidget(self.slider_noise)

        ends_row = QHBoxLayout()
        l0 = QLabel("0.00")
        l0.setObjectName("pageSubtitle")
        l1 = QLabel("1.00")
        l1.setObjectName("pageSubtitle")
        ends_row.addWidget(l0)
        ends_row.addStretch(1)
        ends_row.addWidget(l1)
        e_lay.addLayout(ends_row)

        lbl_to = QLabel("SOUNDNESS CHECK TIMEOUT (0 = NO LIMIT)")
        lbl_to.setObjectName("sectionLabel")
        e_lay.addWidget(lbl_to)
        to_row = QHBoxLayout()
        to_row.setSpacing(10)
        self.spin_soundness_timeout = QSpinBox()
        self.spin_soundness_timeout.setRange(0, 600)
        self.spin_soundness_timeout.setSingleStep(5)
        self.spin_soundness_timeout.setValue(45)
        self.spin_soundness_timeout.setSuffix(" sec")
        self.spin_soundness_timeout.setSpecialValueText("No limit (wait)")
        self.spin_soundness_timeout.setMinimumWidth(148)
        self.spin_soundness_timeout.valueChanged.connect(self._emit_soundness_timeout)
        to_row.addWidget(self.spin_soundness_timeout)
        lbl_to_hint = QLabel("Default 45 sec · Increase or set 0 for complex Petri nets")
        lbl_to_hint.setObjectName("pageSubtitle")
        lbl_to_hint.setWordWrap(True)
        to_row.addWidget(lbl_to_hint, 1)
        e_lay.addLayout(to_row)

        mid_row.addWidget(card_engine, 1)

        # 03. Data Parsing & Locale
        card_locale = self._make_card(
            "03",
            "Data Parsing && Locale",
            "Defaults used when importing new event logs.",
        )
        l_lay = card_locale.layout()

        lbl_dt = QLabel("DEFAULT DATE / TIME FORMAT")
        lbl_dt.setObjectName("sectionLabel")
        l_lay.addWidget(lbl_dt)
        self.combo_date_fmt = QComboBox()
        self.combo_date_fmt.addItems(
            [
                "Auto-detect (ISO / Common)",
                "DD/MM/YYYY HH:mm:ss",
                "MM/DD/YYYY HH:mm:ss",
                "YYYY-MM-DD HH:mm:ss",
            ]
        )
        self.combo_date_fmt.currentIndexChanged.connect(self._emit_parsing_defaults)
        l_lay.addWidget(self.combo_date_fmt)

        pair_row = QHBoxLayout()
        pair_row.setSpacing(10)

        col_d = QVBoxLayout()
        col_d.setSpacing(5)
        lbl_d = QLabel("DEFAULT CSV DELIMITER")
        lbl_d.setObjectName("sectionLabel")
        self.combo_delimiter = QComboBox()
        self.combo_delimiter.addItems(["Auto-detect", "Comma (,)", "Semicolon (;)", "Tab (\\t)"])
        self.combo_delimiter.currentIndexChanged.connect(self._emit_parsing_defaults)
        col_d.addWidget(lbl_d)
        col_d.addWidget(self.combo_delimiter)

        col_e = QVBoxLayout()
        col_e.setSpacing(5)
        lbl_e = QLabel("ENCODING")
        lbl_e.setObjectName("sectionLabel")
        self.combo_encoding = QComboBox()
        self.combo_encoding.addItems(["UTF-8", "UTF-8-SIG", "ISO-8859-1", "CP1252"])
        self.combo_encoding.currentIndexChanged.connect(self._emit_parsing_defaults)
        col_e.addWidget(lbl_e)
        col_e.addWidget(self.combo_encoding)

        pair_row.addLayout(col_d, 1)
        pair_row.addLayout(col_e, 1)
        l_lay.addLayout(pair_row)

        self.locale_note = QFrame(card_locale)
        ln_lay = QHBoxLayout(self.locale_note)
        ln_lay.setContentsMargins(12, 10, 12, 10)
        ln_lay.setSpacing(9)
        self.lbl_note_i = QLabel("i")
        self.lbl_note_i.setFixedSize(18, 18)
        self.lbl_note_i.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_note_txt = QLabel(
            "Locale settings apply to future imports. Existing datasets are not affected."
        )
        self.lbl_note_txt.setWordWrap(True)
        self.lbl_note_txt.setObjectName("pageSubtitle")
        ln_lay.addWidget(self.lbl_note_i)
        ln_lay.addWidget(self.lbl_note_txt, 1)
        l_lay.addWidget(self.locale_note)
        l_lay.addStretch(1)

        mid_row.addWidget(card_locale, 1)
        root.addLayout(mid_row)

        # ========================================= 04. PERFORMANCE & MEMORY
        cpus = os.cpu_count() or 4
        card_mem = self._make_card(
            "04",
            "Performance && Session Memory",
            f"Local CPU load-balancing active ({cpus} logical cores · BLAS/OMP capped to 2 threads) & session RAM.",
        )
        m_lay = card_mem.layout()

        # Warm amber-tinted Local Session Memory card
        self.memory_box = QFrame(card_mem)
        mb_lay = QHBoxLayout(self.memory_box)
        mb_lay.setContentsMargins(14, 12, 14, 12)
        mb_lay.setSpacing(14)

        self.lbl_mem_icon = QLabel()
        self.lbl_mem_icon.setFixedSize(36, 36)
        self.lbl_mem_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mb_lay.addWidget(self.lbl_mem_icon)

        mem_info = QVBoxLayout()
        mem_info.setSpacing(4)
        self.lbl_mem_title = QLabel("Local Session Memory")
        self.lbl_mem = QLabel("0.0 MB used · No dataset currently loaded")
        self.lbl_mem.setObjectName("pageSubtitle")
        self.mem_bar = _MemoryBar(self.memory_box)
        mem_info.addWidget(self.lbl_mem_title)
        mem_info.addWidget(self.lbl_mem)
        mem_info.addWidget(self.mem_bar)
        mb_lay.addLayout(mem_info, 1)

        self.btn_reset = QPushButton("Clear Cache && Reset Workspace")
        self.btn_reset.setObjectName("toolbarBtn")
        self.btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset.setMinimumHeight(34)
        self.btn_reset.clicked.connect(self.reset_workspace_requested.emit)
        mb_lay.addWidget(self.btn_reset, 0, Qt.AlignmentFlag.AlignVCenter)
        m_lay.addWidget(self.memory_box)

        root.addWidget(card_mem)
        root.addStretch(1)

        canvas_lay.addStretch(1)
        canvas_lay.addWidget(center, 10)
        canvas_lay.addStretch(1)
        scroll.setWidget(canvas)

    def _make_card(self, num: str, title: str, subtitle: str) -> QFrame:
        card = QFrame()
        card.setObjectName("discoWhitePanel")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        badge = QLabel(num)
        badge.setFixedSize(26, 26)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setProperty("fluxStepBadge", True)
        hdr.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(1)
        t_lbl = QLabel(title.replace("&&", "&"))
        t_lbl.setProperty("fluxCardTitle", True)
        s_lbl = QLabel(subtitle)
        s_lbl.setObjectName("pageSubtitle")
        col.addWidget(t_lbl)
        col.addWidget(s_lbl)
        hdr.addLayout(col, 1)
        lay.addLayout(hdr)
        return card

    # ------------------------------------------------------------------ API
    def set_event_data(self, event_df: pd.DataFrame | None) -> None:
        self._event_df = event_df
        if event_df is None or event_df.empty:
            self.lbl_mem.setText("0.0 MB used · No dataset currently loaded")
            self.mem_bar.set_ratio(0.0)
        else:
            mb = float(event_df.memory_usage(deep=False).sum()) / (1024.0 * 1024.0)
            self.lbl_mem.setText(
                f"{mb:.1f} MB used by current Event Log ({len(event_df):,} events · {event_df.shape[1]} columns)"
            )
            self.mem_bar.set_ratio(min(1.0, max(0.06, mb / 512.0)))

    def refresh_theme(self) -> None:
        active = get_active_theme_name()
        pal = get_theme_palette()
        self.btn_dark.setChecked(active == "dark")
        self.btn_light.setChecked(active == "light")
        self.btn_dark.update()
        self.btn_light.update()
        self.btn_system.update()
        self.chk_glow.update()
        self.mem_bar.update()

        self._sep_theme.setStyleSheet(f"background: {pal['border']}; border: none;")
        self.lbl_glow_title.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {pal['text']};"
        )
        self.lbl_mem_title.setStyleSheet(
            f"font-size: 12px; font-weight: 700; color: {pal['text']};"
        )
        self.lbl_noise_val.setStyleSheet(
            f"font-family: Consolas, monospace; font-size: 12px; font-weight: 700; color: {pal['accent']};"
        )
        self.locale_note.setStyleSheet(
            f"QFrame {{ background: {pal['inset']}; border: 1px solid {pal['border']}; border-radius: 9px; }}"
        )
        self.lbl_note_i.setStyleSheet(
            f"background: {pal['surface_hi']}; color: {pal['text_muted']}; "
            f"border: 1px solid {pal['border_strong']}; border-radius: 9px; "
            "font-size: 10px; font-weight: 700;"
        )

        # Warm amber box matching Figma screenshot 3 & 4
        if active == "dark":
            self.memory_box.setStyleSheet(
                "QFrame { background: #1A1410; border: 1px solid #3D2B1D; border-radius: 11px; }"
            )
            self.lbl_mem_icon.setStyleSheet(
                "background: #2B1F15; border: 1px solid #4A3321; border-radius: 9px;"
            )
            self.lbl_mem_icon.setPixmap(make_flux_pixmap("cases", "#D97736", 17))
        else:
            self.memory_box.setStyleSheet(
                "QFrame { background: #FFFBEB; border: 1px solid #FDE68A; border-radius: 11px; }"
            )
            self.lbl_mem_icon.setStyleSheet(
                "background: #FEF3C7; border: 1px solid #FCD34D; border-radius: 9px;"
            )
            self.lbl_mem_icon.setPixmap(make_flux_pixmap("cases", "#B45309", 17))

        for lbl in self.findChildren(QLabel):
            if lbl.property("fluxStepBadge"):
                lbl.setStyleSheet(
                    f"background: {pal['surface_hi']}; color: {pal['text_muted']}; "
                    f"border: 1px solid {pal['border_strong']}; border-radius: 6px; "
                    "font-family: Consolas, monospace; font-size: 10px; font-weight: 700;"
                )
            elif lbl.property("fluxCardTitle"):
                lbl.setStyleSheet(
                    f"font-size: 13px; font-weight: 700; color: {pal['text']};"
                )

    # ------------------------------------------------------------------ slots
    def _select_theme(self, theme_name: str) -> None:
        self.theme_changed.emit(theme_name)
        self.refresh_theme()

    def _on_noise_changed(self, value: int) -> None:
        self.lbl_noise_val.setText(f"{value / 100.0:.2f}")
        self._emit_engine_defaults()

    def _emit_engine_defaults(self) -> None:
        algo = str(self.combo_default_algo.currentData() or "inductive")
        orient = str(self.combo_default_orient.currentData() or "LR")
        noise = self.slider_noise.value() / 100.0
        self.engine_defaults_changed.emit(algo, orient, noise)

    def _emit_soundness_timeout(self) -> None:
        self.soundness_timeout_changed.emit(float(self.spin_soundness_timeout.value()))

    def _emit_parsing_defaults(self) -> None:
        self.parsing_defaults_changed.emit(
            self.combo_date_fmt.currentText(),
            self.combo_delimiter.currentText(),
            self.combo_encoding.currentText(),
        )


__all__ = ["SettingsPage"]
