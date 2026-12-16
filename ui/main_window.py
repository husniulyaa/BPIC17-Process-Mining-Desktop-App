"""FluxMine Desktop Application Shell — Process Mining Workspace.

Matches ``UI-fluxmine`` Figma architecture for general-purpose event logs
(Sepsis, BPIC17, CSV, XLSX, XML/XMX, JSON, XES/XES.GZ):
- Left sidebar (228px): Brand mark, clickable Dataset dropdown card,
  Search bar, DISCOVERY (Process Map, Petri Net, Statistics, Cases & Variants),
  spacer, TOOLS (Filters with live count badge, Import Dataset, Export,
  Settings), and bottom Event Log Synced status.
- Top header (58px): Clean breadcrumbs, context-specific right actions, and
  Python Engine readiness pill.
- Live composable workspace filtering from ``FiltersPage`` across all
  Discovery views (just like Fluxicon Disco).
- All 4 reusable feedback elements integrated (`ProcessProgress`,
  `InlineLoader`, `StatusToast`/`ToastManager`, `EmptyErrorState`) plus
  `FluxErrorModal` for behind-the-scenes validation errors.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

import pandas as pd
from PySide6.QtCore import QMetaMethod, QSize, Qt, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.data_contract import CASE_ID_ATTRIBUTE
from core.dataset_loader import load_xes
from ui.disco_widgets import DISCO_QSS
from ui.flux_components import (
    FluxBrandMark,
    FluxErrorModal,
    ToastManager,
    get_active_theme_name,
    get_theme_palette,
    make_flux_icon,
    set_active_theme,
)
from ui.loading_dialog import DiscoLoadingDialog
from ui.pages.case_explorer_page import CaseExplorerPage
from ui.pages.column_mapping_page import ColumnMappingPage
from ui.pages.filters_page import FiltersPage
from ui.pages.overview_page import OverviewPage
from ui.pages.petri_net_page import PetriNetPage
from ui.pages.process_map_page import ProcessMapPage
from ui.pages.settings_page import SettingsPage
from ui.task_scheduler import GLOBAL_TASK_SCHEDULER
from utils.tabular_importer import (
    SUPPORTED_FILE_FILTER,
    apply_column_mapping,
    is_xes_path,
    read_raw_data_file,
)

QSS = DISCO_QSS

TAB_MAP = 0
TAB_PETRI_NET = 1
TAB_STATISTICS = 2
TAB_CASES = 3
TAB_FILTERS = 4
TAB_IMPORT = 5
TAB_SETTINGS = 6

# Backward-compatible alias
TAB_COLUMNS = TAB_IMPORT
TAB_OVERVIEW = TAB_STATISTICS

# (index, label, breadcrumb_title, tooltip, icon_name, group)
NAV_SPECS: list[tuple[int, str, str, str, str, str]] = [
    (TAB_MAP, "Process Map", "Process Map", "Interactive Directly-Follows Process Map", "map", "DISCOVERY"),
    (TAB_PETRI_NET, "Petri Net", "Petri Net", "Alpha, Heuristics & Inductive Miner Petri Net Discovery", "net", "DISCOVERY"),
    (TAB_STATISTICS, "Statistics", "Statistics & Analytics", "Universal Event Log Statistics & Attribute Breakdown", "stats", "DISCOVERY"),
    (TAB_CASES, "Cases && Variants", "Cases & Variants", "Inspect Process Variants & Individual Case Timelines", "cases", "DISCOVERY"),
    (TAB_FILTERS, "Filters", "Log Filters", "Universal Performance, Endpoint, Rework & Follower Filters", "filter", "TOOLS"),
    (TAB_IMPORT, "Import Dataset", "Import Dataset", "Import CSV, Excel, JSON, XML, or XES & Map Columns", "copy", "TOOLS"),
    (TAB_SETTINGS, "Settings", "Settings", "Appearance, Mining Engine, Locale & Performance", "settings", "TOOLS"),
]


class _FileReadWorker(QThread):
    """Reads any supported event log or tabular file off the UI thread."""

    stage_changed = Signal(str)
    loaded = Signal(object, dict)
    failed = Signal(str)

    def __init__(
        self,
        path: str,
        *,
        encoding: str = "utf-8",
        delimiter: str = "auto",
        use_quotes: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._path = path
        self._encoding = encoding
        self._delimiter = delimiter
        self._use_quotes = use_quotes

    def run(self) -> None:
        try:
            fname = Path(self._path).name
            if is_xes_path(self._path):
                self.stage_changed.emit(f"Reading XES event log '{fname}'…")
                df, meta = load_xes(self._path)
                self.loaded.emit(
                    df,
                    {
                        "source_path": self._path,
                        "is_xes": True,
                        "format": "XES",
                        "row_count": int(meta["event_count"]),
                        "case_count": int(meta["case_count"]),
                    },
                )
            else:
                self.stage_changed.emit(f"Parsing tabular dataset '{fname}'…")
                raw_df, info = read_raw_data_file(
                    self._path,
                    encoding=self._encoding,
                    delimiter=self._delimiter,
                    use_quotes=self._use_quotes,
                )
                info["is_xes"] = False
                self.loaded.emit(raw_df, info)
        except Exception as exc:
            self.failed.emit(str(exc))


class _ColumnMapWorker(QThread):
    """Applies column roles & timestamp parsing off the UI thread."""

    stage_changed = Signal(str)
    mapped = Signal(object, dict)
    failed = Signal(str)

    def __init__(
        self,
        raw_df: pd.DataFrame,
        role_map: dict[str, str],
        ts_format: str,
        source_path: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._raw_df = raw_df
        self._role_map = dict(role_map)
        self._ts_format = ts_format
        self._source_path = source_path

    def run(self) -> None:
        try:
            self.stage_changed.emit("Normalizing timestamps and case identifiers…")
            clean_df, meta = apply_column_mapping(
                self._raw_df,
                self._role_map,
                timestamp_format_key=self._ts_format,
            )
            meta["source_path"] = self._source_path
            self.stage_changed.emit("Finalizing process event log…")
            self.mapped.emit(clean_df, meta)
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    """FluxMine Process Mining Desktop Workspace."""

    dataset_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("FluxMine · Disco - Lite (by Kelompok 7) — Process Mining Workspace")
        self.resize(1400, 880)
        self.setMinimumSize(1080, 680)

        self.dataset_path: str | None = None
        self.event_df: pd.DataFrame | None = None
        self._full_event_df: pd.DataFrame | None = None
        self._dataset_display_name: str = "No dataset"
        self._active_filter_count: int = 0
        self._filter_summary: str = ""
        self._file_worker: _FileReadWorker | None = None
        self._map_worker: _ColumnMapWorker | None = None

        self._loading_dialog = DiscoLoadingDialog(self)
        self._build_ui()
        self.apply_theme(get_active_theme_name())

    # --------------------------------------------------- UI CONSTRUCTION
    def _build_ui(self) -> None:
        root = QWidget(self)
        self.setCentralWidget(root)

        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        # ================================================= LEFT SIDEBAR (228px)
        self.sidebar = QFrame(root)
        self.sidebar.setObjectName("fluxSidebar")
        self.sidebar.setFixedWidth(228)
        sb = QVBoxLayout(self.sidebar)
        sb.setContentsMargins(14, 16, 14, 14)
        sb.setSpacing(10)

        # 1. Brand Logo (EXACT UI-fluxmine: 3 lime bars + fluxmine)
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(4, 2, 4, 6)
        brand_row.setSpacing(9)
        self.brand_mark = FluxBrandMark(self.sidebar)
        self.lbl_brand = QLabel()
        self.lbl_brand.setTextFormat(Qt.TextFormat.RichText)
        brand_row.addWidget(self.brand_mark)
        brand_row.addWidget(self.lbl_brand, 1)
        sb.addLayout(brand_row)

        # 2. Dataset Selector Dropdown Card (EXACT UI-fluxmine!)
        self.dataset_card = QPushButton(self.sidebar)
        self.dataset_card.setObjectName("fluxDatasetCard")
        self.dataset_card.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dataset_card.setFixedHeight(52)
        self.dataset_card.clicked.connect(self._open_dataset_menu)

        dc_lay = QHBoxLayout(self.dataset_card)
        dc_lay.setContentsMargins(10, 7, 10, 7)
        dc_lay.setSpacing(10)

        self.lbl_ds_badge = QLabel("X")
        self.lbl_ds_badge.setFixedSize(28, 28)
        self.lbl_ds_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dc_lay.addWidget(self.lbl_ds_badge)

        dc_txt = QVBoxLayout()
        dc_txt.setSpacing(1)
        self.lbl_ds_eyebrow = QLabel("DATASET")
        self.lbl_ds_eyebrow.setStyleSheet(
            "font-size: 9px; font-weight: 700; letter-spacing: 0.7px; color: #646970; background: transparent;"
        )
        self.lbl_dataset_name = QLabel("+ Import New Dataset")
        dc_txt.addWidget(self.lbl_ds_eyebrow)
        dc_txt.addWidget(self.lbl_dataset_name)
        dc_lay.addLayout(dc_txt, 1)

        self.lbl_ds_chev = QLabel("▾")
        self.lbl_ds_chev.setStyleSheet("color: #8E9299; font-size: 11px; background: transparent;")
        dc_lay.addWidget(self.lbl_ds_chev)
        sb.addWidget(self.dataset_card)

        # 3. Quick Search Bar (Ctrl+K)
        self.txt_quick_search = QLineEdit(self.sidebar)
        self.txt_quick_search.setPlaceholderText("Search anything…   Ctrl+K")
        self.txt_quick_search.setFixedHeight(34)
        self.txt_quick_search.returnPressed.connect(self._on_quick_search)
        sb.addWidget(self.txt_quick_search)

        sc_k = QShortcut(QKeySequence("Ctrl+K"), self)
        sc_k.activated.connect(self.txt_quick_search.setFocus)

        # 4. Navigation Pages & Groups
        self.stack = QStackedWidget(root)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.nav_buttons: list[QPushButton] = []
        self._nav_icon_names: dict[int, str] = {}

        self.map_page = ProcessMapPage()
        self.petri_net_page = PetriNetPage()
        self.overview_page = OverviewPage()
        self.case_explorer_page = CaseExplorerPage()
        self.filters_page = FiltersPage()
        self.columns_page = ColumnMappingPage()
        self.settings_page = SettingsPage()

        self.pages: list[QWidget] = [
            self.map_page,
            self.petri_net_page,
            self.overview_page,
            self.case_explorer_page,
            self.filters_page,
            self.columns_page,
            self.settings_page,
        ]
        self.discovery_pages: list[QWidget] = [
            self.map_page,
            self.petri_net_page,
            self.overview_page,
            self.case_explorer_page,
        ]
        for page in self.pages:
            self.stack.addWidget(page)

        # Build DISCOVERY group
        sb.addSpacing(4)
        self._lbl_grp_disc = QLabel("DISCOVERY")
        self._lbl_grp_disc.setObjectName("sectionLabel")
        self._lbl_grp_disc.setContentsMargins(8, 2, 0, 2)
        sb.addWidget(self._lbl_grp_disc)

        _btn_by_idx: dict[int, QPushButton] = {}
        for idx, label, _bc, tip, ico_name, grp in NAV_SPECS:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("fluxNavBtn")
            btn.setCheckable(True)
            btn.setIconSize(QSize(16, 16))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tip)
            self.group.addButton(btn, idx)
            self.nav_buttons.append(btn)
            self._nav_icon_names[idx] = ico_name
            _btn_by_idx[idx] = btn
            if grp == "DISCOVERY":
                sb.addWidget(btn)

        # Push TOOLS to bottom (EXACT UI-fluxmine Sidebar!)
        sb.addStretch(1)

        self._lbl_grp_tools = QLabel("TOOLS")
        self._lbl_grp_tools.setObjectName("sectionLabel")
        self._lbl_grp_tools.setContentsMargins(8, 2, 0, 2)
        sb.addWidget(self._lbl_grp_tools)

        sb.addWidget(_btn_by_idx[TAB_FILTERS])
        sb.addWidget(_btn_by_idx[TAB_IMPORT])
        sb.addWidget(_btn_by_idx[TAB_SETTINGS])

        # 5. Bottom Event Log Synced Indicator
        self._sync_sep = QFrame(self.sidebar)
        self._sync_sep.setFixedHeight(1)
        sb.addSpacing(4)
        sb.addWidget(self._sync_sep)

        sync_row = QHBoxLayout()
        sync_row.setContentsMargins(6, 4, 4, 0)
        sync_row.setSpacing(8)
        self.lbl_sync_dot = QLabel("●")
        self.lbl_sync_dot.setStyleSheet("color: #646970; font-size: 10px;")
        sync_col = QVBoxLayout()
        sync_col.setSpacing(1)
        self.lbl_sync_title = QLabel("No event log loaded")
        self.lbl_sync_title.setStyleSheet("font-size: 11px; font-weight: 600; color: #AEB1B5;")
        self.lbl_dataset_badge = QLabel("Click Dataset above to open")
        self.lbl_dataset_badge.setStyleSheet("font-size: 9px; color: #777C82;")
        sync_col.addWidget(self.lbl_sync_title)
        sync_col.addWidget(self.lbl_dataset_badge)
        sync_row.addWidget(self.lbl_sync_dot, 0, Qt.AlignmentFlag.AlignTop)
        sync_row.addLayout(sync_col, 1)
        sb.addLayout(sync_row)

        shell.addWidget(self.sidebar)

        # ================================================= RIGHT MAIN COLUMN
        main_col = QVBoxLayout()
        main_col.setContentsMargins(0, 0, 0, 0)
        main_col.setSpacing(0)

        # Top FluxMine Header Bar (58px, clean Figma breadcrumbs + context actions)
        header = QFrame(root)
        header.setObjectName("fluxHeader")
        header.setFixedHeight(58)
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(22, 0, 20, 0)
        h_layout.setSpacing(10)

        self.lbl_breadcrumbs = QLabel()
        self.lbl_breadcrumbs.setTextFormat(Qt.TextFormat.RichText)
        h_layout.addWidget(self.lbl_breadcrumbs, 1)

        # Context-specific header widgets (shown only on matching tabs!)
        self.lbl_header_filter_pill = QLabel()
        self.lbl_header_filter_pill.hide()
        h_layout.addWidget(self.lbl_header_filter_pill)

        self.btn_header_export = QPushButton("Export report")
        self.btn_header_export.setObjectName("toolbarBtn")
        self.btn_header_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_header_export.clicked.connect(self._export_active_page)
        h_layout.addWidget(self.btn_header_export)

        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.RichText)
        h_layout.addWidget(self.status)

        main_col.addWidget(header)
        main_col.addWidget(self.stack, 1)
        shell.addLayout(main_col, 1)

        # Floating ToastManager overlay (reusable StatusToast stack)
        self.toast_manager = ToastManager(self)

        # Wire navigation & pages
        self.group.idClicked.connect(self._on_nav_clicked)
        self._switch_to_tab(TAB_PETRI_NET)

        self.columns_page.open_file_requested.connect(self._on_import)
        self.columns_page.reload_csv_requested.connect(self._reload_csv_with_options)
        self.columns_page.mapping_applied.connect(self._apply_column_mapping)

        self.petri_net_page.toast_requested.connect(self.show_toast)
        self.filters_page.filter_applied.connect(self._on_filters_applied)
        self.filters_page.filter_cleared.connect(self._on_filters_cleared)
        self.filters_page.open_case_requested.connect(self.open_case_in_explorer)

        self.settings_page.theme_changed.connect(self.apply_theme)
        self.settings_page.engine_defaults_changed.connect(self._on_engine_defaults_changed)
        self.settings_page.soundness_timeout_changed.connect(
            lambda sec: setattr(
                self.petri_net_page,
                "_soundness_timeout",
                None if sec <= 0 else float(sec),
            )
        )
        self.settings_page.reset_workspace_requested.connect(self._reset_workspace)

        self.overview_page.open_case_requested.connect(
            lambda cid: self.open_case_in_explorer(cid)
        )

        self._set_status("Ready", "ok")

    # --------------------------------------------------- PUBLIC CONTRACT
    def show_toast(
        self,
        variant: str,
        title: str,
        description: str = "",
        duration_ms: int = 4500,
    ) -> None:
        self.toast_manager.show_toast(
            variant, title, description, duration_ms=duration_ms
        )

    def apply_theme(self, theme_name: str) -> None:
        set_active_theme(theme_name)
        pal = get_theme_palette()
        is_dark = pal["name"] == "dark"

        self.lbl_brand.setText(
            f'<span style="font-size:17px; font-weight:800; color:{pal["text"]}; letter-spacing:-0.4px;">'
            f'flux<span style="color:{pal["accent"]};">mine</span></span>'
        )
        self.lbl_ds_badge.setStyleSheet(
            f"background: {pal['accent_soft']}; color: {pal['accent']}; "
            f"border: 1px solid {pal['border_strong']}; border-radius: 7px; "
            "font-size: 11px; font-weight: 800;"
        )
        self.lbl_dataset_name.setStyleSheet(
            f"font-size: 12px; font-weight: 700; color: {pal['text']}; background: transparent;"
        )
        self._sync_sep.setStyleSheet(f"background: {pal['border']}; border: none;")

        # Refresh crisp SVG sidebar icons for Normal & Active states
        # Active sidebar pill is ALWAYS #C2FF3D lime with #101300 dark text in both Dark & Light modes
        normal_ico_col = pal["text_muted"]
        active_ico_col = "#101300"
        self.brand_mark.update()
        for btn in self.nav_buttons:
            idx = self.group.id(btn)
            ico_name = self._nav_icon_names.get(idx, "stats")
            btn.setIcon(make_flux_icon(ico_name, normal_ico_col, active_ico_col, 16))
        self.btn_header_export.setIcon(make_flux_icon("export", pal["text_secondary"], None, 14))

        # Refresh child pages
        self.columns_page.refresh_theme()
        self.petri_net_page.refresh_theme()
        self.overview_page.refresh_theme()
        self.filters_page.refresh_theme()
        self.settings_page.refresh_theme()
        if hasattr(self.map_page, "refresh_theme"):
            self.map_page.refresh_theme()
        self.case_explorer_page.timeline_table.viewport().update()
        if self.case_explorer_page.graph_widget.widget() is not None:
            self.case_explorer_page.graph_widget.widget().update()

        self.lbl_header_filter_pill.setStyleSheet(
            f"background: {pal['emerald_soft']}; color: {pal['emerald']}; "
            f"border: 1px solid {pal['border_strong']}; border-radius: 12px; "
            "padding: 4px 12px; font-size: 11px; font-weight: 700;"
        )
        self._update_header_context(self.stack.currentIndex())
        self._set_status("Ready" if not is_dark else "Ready", "ok")

    def set_event_data(
        self,
        df: pd.DataFrame | None,
        path: str | None = None,
        *,
        sync_columns_page: bool = True,
        case_count: int | None = None,
    ) -> None:
        GLOBAL_TASK_SCHEDULER.reset_generation()
        self._full_event_df = df
        self.event_df = df
        self._active_filter_count = 0
        self._filter_summary = ""
        self._update_filter_nav_label()

        if path is not None:
            self.dataset_path = path

        if sync_columns_page:
            self.columns_page.set_raw_dataframe(df, source_path=self.dataset_path or "")

        for page in self.discovery_pages:
            page.set_event_data(df)
        self.filters_page.set_event_data(df)
        self.settings_page.set_event_data(df)

        if df is None or df.empty:
            self._dataset_display_name = "No dataset"
            self.lbl_dataset_name.setText("+ Import New Dataset")
            self.lbl_dataset_badge.setText("Click Dataset above to open")
            self.lbl_sync_title.setText("No event log loaded")
            self.lbl_sync_dot.setStyleSheet("color: #646970; font-size: 10px;")
            self._set_status("Ready", None)
        else:
            case_cnt = (
                int(case_count)
                if case_count is not None
                else (
                    int(df[CASE_ID_ATTRIBUTE].nunique())
                    if CASE_ID_ATTRIBUTE in df.columns
                    else 0
                )
            )
            display_name = (
                Path(self.dataset_path).name
                if self.dataset_path and not self.dataset_path.startswith("(")
                else (self.dataset_path or "Active Event Log")
            )
            self._dataset_display_name = display_name
            short_name = display_name if len(display_name) <= 21 else display_name[:19] + "…"
            self.lbl_dataset_name.setText(short_name)
            self.lbl_dataset_name.setToolTip(display_name)
            self.lbl_dataset_badge.setText(f"{case_cnt:,} cases · {len(df):,} events")
            self.lbl_sync_title.setText("Event log synced")
            self.lbl_sync_dot.setStyleSheet("color: #55DB8A; font-size: 10px;")
            self._set_status("Ready", "ok")

        self._update_header_context(self.stack.currentIndex())

    def load_data_file(
        self,
        path: str,
        *,
        encoding: str = "utf-8",
        delimiter: str = "auto",
        use_quotes: bool = True,
    ) -> None:
        if self._file_worker is not None and self._file_worker.isRunning():
            return
        self.dataset_path = path
        self._set_status("Loading…", "busy")

        fname = Path(path).name
        if self.isVisible():
            self._loading_dialog.start(
                f"Opening '{fname}'…",
                "Reading event log and validating structure…",
            )

        worker = _FileReadWorker(
            path,
            encoding=encoding,
            delimiter=delimiter,
            use_quotes=use_quotes,
            parent=self,
        )
        worker.stage_changed.connect(self._loading_dialog.update_stage)
        worker.loaded.connect(self._on_raw_file_loaded)
        worker.failed.connect(self._on_file_load_failed)
        worker.finished.connect(self._on_file_worker_finished)
        self._file_worker = worker
        worker.start()

    def show_error(self, message: str) -> None:
        self._loading_dialog.finish()
        self._set_status("Error", "err")
        if self.isVisible():
            modal = FluxErrorModal(
                "Event Log Error",
                message,
                button_label="Close",
                parent=self,
            )
            modal.exec()

    def open_case_in_explorer(
        self,
        case_id: str,
        highlight_activities: Sequence[str] | None = None,
    ) -> None:
        self._switch_to_tab(TAB_CASES)
        self.case_explorer_page.select_case(
            case_id,
            highlight_activities=highlight_activities,
        )

    def resizeEvent(self, event: Any) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.toast_manager.reposition()

    def closeEvent(self, event: Any) -> None:  # noqa: N802
        self._loading_dialog.finish()
        self.petri_net_page.inline_loader.stop()
        self.petri_net_page.progress_card.stop()
        self.overview_page.inline_loader.stop()
        GLOBAL_TASK_SCHEDULER.shutdown(timeout_ms=2500)
        for worker in (self._file_worker, self._map_worker):
            if worker is not None and worker.isRunning():
                worker.wait(2000)
        super().closeEvent(event)

    # --------------------------------------------------- INTERNALS
    def _open_dataset_menu(self) -> None:
        menu = QMenu(self)
        pal = get_theme_palette()
        act_open = menu.addAction(
            make_flux_icon("plus", pal["accent"], size=15),
            "Open Event Log / CSV / XES…",
        )
        act_open.triggered.connect(self._on_import)

        act_cols = menu.addAction(
            make_flux_icon("copy", pal["text_secondary"], size=15),
            "Configure Columns && Mapping",
        )
        act_cols.triggered.connect(lambda: self._switch_to_tab(TAB_IMPORT))

        menu.addSeparator()
        act_demo = menu.addAction(
            make_flux_icon("play", pal["emerald"], size=15),
            "Load Sample Process Log (Demo)",
        )
        act_demo.triggered.connect(self._load_sample_log)

        menu.exec(self.dataset_card.mapToGlobal(self.dataset_card.rect().bottomLeft()))

    def _on_quick_search(self) -> None:
        q = self.txt_quick_search.text().strip().lower()
        if not q:
            return
        for idx, _lbl, bc, _tip, _ico, _grp in NAV_SPECS:
            if q in bc.lower():
                self._switch_to_tab(idx)
                self.txt_quick_search.clear()
                return
        # Otherwise jump to Statistics and filter activities
        self._switch_to_tab(TAB_STATISTICS)
        self.overview_page.txt_search.setText(self.txt_quick_search.text().strip())

    def _on_nav_clicked(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self._update_header_context(index)

    def _switch_to_tab(self, index: int) -> None:
        btn = self.group.button(index)
        if btn is not None:
            btn.setChecked(True)
        self.stack.setCurrentIndex(index)
        self._update_header_context(index)

    def _update_header_context(self, index: int) -> None:
        pal = get_theme_palette()
        bc_title = next((bc for i, _l, bc, _t, _ic, _g in NAV_SPECS if i == index), "Workspace")

        if index == TAB_SETTINGS:
            self.lbl_breadcrumbs.setText(
                f'<span style="color:{pal["text_muted"]}; font-size:12px;">Workspace</span>'
                f'<span style="color:{pal["text_subtle"]};">&nbsp;&nbsp;/&nbsp;&nbsp;</span>'
                f'<span style="color:{pal["text"]}; font-size:12px; font-weight:700;">Settings</span>'
            )
        else:
            self.lbl_breadcrumbs.setText(
                f'<span style="color:{pal["text_muted"]}; font-size:12px;">Workspace</span>'
                f'<span style="color:{pal["text_subtle"]};">&nbsp;&nbsp;/&nbsp;&nbsp;</span>'
                f'<span style="color:{pal["text_muted"]}; font-size:12px;">{self._dataset_display_name}</span>'
                f'<span style="color:{pal["text_subtle"]};">&nbsp;&nbsp;/&nbsp;&nbsp;</span>'
                f'<span style="color:{pal["text"]}; font-size:12px; font-weight:700;">{bc_title}</span>'
            )

        # Context-specific header controls matching Figma!
        show_export = index in (TAB_PETRI_NET, TAB_STATISTICS, TAB_CASES, TAB_MAP)
        self.btn_header_export.setVisible(show_export)
        if index == TAB_PETRI_NET:
            self.btn_header_export.setText(" Export PNG / SVG")
        elif index == TAB_STATISTICS:
            self.btn_header_export.setText(" Export report")
        elif index == TAB_CASES:
            self.btn_header_export.setText(" Export selection")
        else:
            self.btn_header_export.setText(" Export")

        if self._active_filter_count > 0 and self._filter_summary:
            self.lbl_header_filter_pill.setText(f"● {self._filter_summary}")
            self.lbl_header_filter_pill.show()
        else:
            self.lbl_header_filter_pill.hide()

    def _update_filter_nav_label(self) -> None:
        btn = self.group.button(TAB_FILTERS)
        if btn is not None:
            if self._active_filter_count > 0:
                btn.setText(f"  Filters   [{self._active_filter_count}]")
            else:
                btn.setText("  Filters")

    def _on_filters_applied(
        self,
        filtered_df: pd.DataFrame,
        active_count: int,
        summary: str,
    ) -> None:
        self._active_filter_count = active_count
        self._filter_summary = summary if active_count > 0 else ""
        self._update_filter_nav_label()
        self.event_df = filtered_df if active_count > 0 else self._full_event_df
        for page in self.discovery_pages:
            page.set_event_data(self.event_df)
        self._update_header_context(self.stack.currentIndex())
        if self.isVisible():
            self.show_toast("success", "Log Filters Applied", summary)

    def _on_filters_cleared(self) -> None:
        self._active_filter_count = 0
        self._filter_summary = ""
        self._update_filter_nav_label()
        self.event_df = self._full_event_df
        for page in self.discovery_pages:
            page.set_event_data(self.event_df)
        self._update_header_context(self.stack.currentIndex())
        if self.isVisible():
            self.show_toast("info", "Filters Cleared", "Showing full unfiltered event log.")

    def _on_engine_defaults_changed(
        self,
        algo_key: str,
        orientation: str,
        noise: float,
    ) -> None:
        idx = self.petri_net_page.combo_algo.findData(algo_key)
        if idx >= 0:
            self.petri_net_page.combo_algo.setCurrentIndex(idx)
        self.petri_net_page.spin_noise.setValue(noise)
        self.petri_net_page.orient_toggle.set_current(orientation)
        self.petri_net_page._on_orientation_changed(orientation)

    def _reset_workspace(self) -> None:
        self.dataset_path = None
        self.set_event_data(None, path=None, sync_columns_page=True)
        if self.isVisible():
            self.show_toast("info", "Workspace Reset", "Cached session data cleared.")

    def _on_raw_file_loaded(self, df: pd.DataFrame, info: dict[str, Any]) -> None:
        self._loading_dialog.finish()
        src_path = str(info.get("source_path") or self.dataset_path or "")
        if info.get("is_xes"):
            self.set_event_data(
                df,
                path=src_path,
                sync_columns_page=True,
                case_count=info.get("case_count"),
            )
            if self.stack.currentIndex() in (TAB_IMPORT, TAB_SETTINGS):
                self._switch_to_tab(TAB_PETRI_NET)
            if self.isVisible():
                self.show_toast(
                    "success",
                    "Event Log Loaded",
                    f"{Path(src_path).name} · {info.get('case_count', 0):,} cases · {len(df):,} events",
                )
        else:
            self.columns_page.set_raw_dataframe(df, source_path=src_path)
            fname = Path(src_path).name if src_path else "Data table"
            self._dataset_display_name = fname
            self.lbl_dataset_name.setText(fname if len(fname) <= 21 else fname[:19] + "…")
            self.lbl_dataset_badge.setText(f"{len(df):,} raw rows")
            self._set_status("Map columns", "busy")
            self._switch_to_tab(TAB_IMPORT)
            if self.isVisible():
                self.show_toast(
                    "info",
                    "Map Columns",
                    f"Verify Case ID, Activity, and Timestamp for '{fname}', then click Start Import.",
                )

    def _on_file_load_failed(self, msg: str) -> None:
        self.show_error(f"Could not read event log file:\n{msg}")

    def _on_file_worker_finished(self) -> None:
        self._file_worker = None

    def _reload_csv_with_options(
        self,
        path: str,
        encoding: str,
        delimiter: str,
        use_quotes: bool,
    ) -> None:
        self.load_data_file(
            path, encoding=encoding, delimiter=delimiter, use_quotes=use_quotes
        )

    def _apply_column_mapping(
        self,
        raw_df: pd.DataFrame,
        role_map: dict[str, str],
        ts_format: str,
        source_path: str,
    ) -> None:
        if self._map_worker is not None and self._map_worker.isRunning():
            return
        self._set_status("Importing…", "busy")
        if self.isVisible():
            self._loading_dialog.start(
                "Building Process Event Log…",
                "Mapping Case ID, Timestamp, Activity, and attributes…",
            )
        worker = _ColumnMapWorker(
            raw_df,
            role_map,
            ts_format,
            source_path or (self.dataset_path or ""),
            parent=self,
        )
        worker.stage_changed.connect(self._loading_dialog.update_stage)
        worker.mapped.connect(self._on_mapping_succeeded)
        worker.failed.connect(self._on_mapping_failed)
        worker.finished.connect(self._on_map_worker_finished)
        self._map_worker = worker
        worker.start()

    def _on_mapping_succeeded(self, clean_df: pd.DataFrame, meta: dict[str, Any]) -> None:
        self._loading_dialog.finish()
        src = str(meta.get("source_path") or self.dataset_path or "")
        self.set_event_data(
            clean_df,
            path=src,
            sync_columns_page=False,
            case_count=int(meta.get("case_count", 0)),
        )
        self._switch_to_tab(TAB_PETRI_NET)
        warnings = meta.get("warnings") or []
        if warnings and self.isVisible():
            self.show_toast(
                "warning",
                "Imported with Data Cleansing",
                f"{int(meta['case_count']):,} cases · {int(meta['event_count']):,} events. "
                + "; ".join(warnings[:2]),
                duration_ms=7000,
            )
        elif self.isVisible():
            self.show_toast(
                "success",
                "Import Completed",
                f"{int(meta['case_count']):,} cases · {int(meta['event_count']):,} valid events ready.",
            )

    def _on_mapping_failed(self, msg: str) -> None:
        self.show_error(f"Column mapping validation failed:\n{msg}")

    def _on_map_worker_finished(self) -> None:
        self._map_worker = None

    def _export_active_page(self) -> None:
        current = self.stack.currentWidget()
        if current is self.petri_net_page:
            self.petri_net_page._on_export_svg()
        elif hasattr(current, "export_current_table"):
            current.export_current_table()
        elif hasattr(current, "export_current_case_csv"):
            current.export_current_case_csv()
        elif hasattr(current, "export_results"):
            current.export_results()
        else:
            self._switch_to_tab(TAB_STATISTICS)

    def _set_status(self, text: str, state: str | None) -> None:
        dot_color = {
            "ok": "#55DB8A",
            "err": "#F87171",
            "busy": "#FBBF24",
            None: "#646970",
        }.get(state, "#646970")
        pal = get_theme_palette()
        self.status.setText(
            f'<span style="background:{pal["surface"]}; border:1px solid {pal["border"]}; '
            f'border-radius:12px; padding:4px 10px;">'
            f'<span style="color:{dot_color}; font-size:11px;">●</span>&nbsp;'
            f'<span style="color:{pal["text_muted"]}; font-size:11px;">Python Engine: </span>'
            f'<span style="color:{pal["text"]}; font-size:11px; font-weight:700;">{text}</span>'
            f'</span>'
        )

    def _on_import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Event Log or Tabular Data File",
            self.dataset_path or "",
            SUPPORTED_FILE_FILTER,
        )
        if path:
            self.dataset_requested.emit(path)
            # PySide6: receivers() hanya menerima string; pakai isSignalConnected.
            # Jika pengecekan gagal, anggap sinyal sudah terhubung (seperti di main.py)
            # agar file tidak dimuat dua kali.
            try:
                connected = self.isSignalConnected(
                    QMetaMethod.fromSignal(self.dataset_requested)
                )
            except Exception:  # noqa: BLE001
                connected = True
            if not connected:
                self.load_data_file(path)

    def _load_sample_log(self) -> None:
        df = _demo_df(160)
        self.set_event_data(df, path="Sample Process Log.xes", sync_columns_page=True)
        if self.stack.currentIndex() in (TAB_IMPORT, TAB_SETTINGS):
            self._switch_to_tab(TAB_STATISTICS)
        if self.isVisible():
            self.show_toast(
                "success",
                "Sample Log Loaded",
                "160 synthetic cases ready across Process Map, Petri Net, Statistics, and Filters.",
            )


def _demo_df(n: int = 160) -> pd.DataFrame:
    """Synthetic process event log for instant workspace preview & unit testing."""
    import random
    from datetime import datetime, timedelta, timezone

    rng = random.Random(42)
    base = datetime(2024, 1, 2, 8, 30, tzinfo=timezone.utc)
    rows: list[dict[str, Any]] = []
    loan_goals = ["Home improvement", "Car", "Existing loan takeover", "Not specified"]

    for i in range(n):
        cid = f"Case_{100000 + i}"
        t = base + timedelta(hours=i * 3, minutes=rng.randint(0, 55))
        goal = loan_goals[i % len(loan_goals)]
        req_amt = float(rng.choice([5000, 10000, 15000, 22500, 35000]))

        def add_ev(act: str, res: str, lc: str = "complete", mins: int = 30) -> None:
            nonlocal t
            t = t + timedelta(minutes=mins)
            rows.append(
                {
                    "case:concept:name": cid,
                    "concept:name": act,
                    "time:timestamp": t,
                    "org:resource": res,
                    "lifecycle:transition": lc,
                    "Category": goal,
                    "Amount": req_amt,
                }
            )

        u1 = f"User_{rng.randint(1, 18)}"
        u2 = f"User_{rng.randint(1, 18)}"
        add_ev("A_Create Application", u1, mins=0)
        add_ev("A_Submitted", u1, mins=rng.randint(1, 30))
        add_ev("W_Handle leads", u1, mins=rng.randint(10, 240))
        add_ev("W_Complete application", u2, mins=rng.randint(30, 720))
        add_ev("A_Accepted", u2, mins=rng.randint(15, 180))
        add_ev("O_Create Offer", u2, mins=rng.randint(5, 90))
        add_ev("O_Sent (mail and online)", u2, mins=rng.randint(2, 30))
        add_ev("W_Call after offers", u2, mins=rng.randint(120, 2880))

        bucket = i % 10
        if bucket in (0, 1):
            add_ev("O_Cancelled", u2, mins=rng.randint(60, 1440))
            add_ev("O_Create Offer", u1, mins=rng.randint(30, 360))
            add_ev("O_Accepted", u1, mins=rng.randint(120, 2880))
            add_ev("A_Pending", u1, mins=rng.randint(10, 120))
        elif bucket == 2:
            officer = f"User_Audit_{rng.randint(1, 4)}"
            add_ev("W_Assess Potential Fraud", officer, lc="start", mins=60)
            add_ev("W_Assess Potential Fraud", officer, lc="complete", mins=45)
            add_ev("W_Assess Potential Fraud", officer, lc="complete", mins=180)
            add_ev("O_Refused", officer, mins=90)
        elif bucket in (4, 5):
            add_ev("O_Cancelled", u2, mins=rng.randint(240, 4320))
        else:
            add_ev("W_Validate application", u1, mins=rng.randint(60, 1440))
            add_ev("O_Accepted", u1, mins=rng.randint(60, 1440))
            add_ev("A_Pending", u1, mins=rng.randint(15, 90))

    return pd.DataFrame(rows)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    window = MainWindow()
    if "--demo" in sys.argv:
        window._load_sample_log()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()