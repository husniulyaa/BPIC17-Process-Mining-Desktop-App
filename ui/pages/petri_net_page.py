"""FluxMine Tahap 2 Process Discovery, Petri Net Visualization & Evaluation page.

Matches ``UI-fluxmine`` (PetriCanvas + PetriInspector) while integrating all
Tahap 2 backend modules (F08–F12) through ``GLOBAL_TASK_SCHEDULER``:
- Dark obsidian / light-adaptive Petri net canvas with floating status pill,
  bottom floating toolbar (Horizontal|Vertical, Zoom, Fit, PNG, SVG), and
  reusable ``EmptyErrorState``, ``InlineLoader``, ``ProcessProgress``, & ``StatusToast``.
- Right-side ``Petri Net Generator`` inspector with:
  * Card 01: Algorithm selector (Inductive Miner / Alpha Miner), Noise threshold
    slider (default 0.00), ``FluxToggleSwitch`` toggles (Show Silent τ, Place IDs,
    Evaluate Soundness & Metrics), Generate & Compare CTAs.
  * Card 02: 2x2 ``FluxQualityRing`` circular gauges (Fitness, Precision,
    Generalization, Simplicity) + explicit ``N/A`` reason alert box.
  * Card 03: Net structure counts, Soundness badge, & interactive Alpha vs
    Inductive comparison table + CSV export.
"""

from __future__ import annotations

import gc
import math
from pathlib import Path
from typing import Any

import pandas as pd
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGraphicsEllipseItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsTextItem,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui.disco_widgets import DiscoSegmentedToggle, make_disco_search
from ui.flux_components import (
    EmptyErrorState,
    FluxQualityRing,
    FluxToggleSwitch,
    InlineLoader,
    ProcessProgress,
    StatusToast,
    get_theme_palette,
)
from ui.tahap2_adapters import (
    ALGORITHM_LABELS,
    ALGO_ALPHA,
    ALGO_HEURISTICS,
    ALGO_INDUCTIVE,
    GUI_SOUNDNESS_TIMEOUT,
    get_module_integration_status,
    run_discovery_algorithm,
    run_model_evaluation,
)
from ui.task_scheduler import GLOBAL_TASK_SCHEDULER
from utils.exporter import export_rows_to_csv, sanitize_filename_component
from utils.petri_net_exporter import export_scene_to_png, export_scene_to_svg
from utils.petri_net_layout import compute_petri_net_layout

LARGE_LOG_EVAL_THRESHOLD = 100_000


def _run_discovery_and_eval_job(
    event_df: pd.DataFrame,
    algorithms: list[str],
    *,
    noise_threshold: float,
    run_evaluation: bool,
    emit_stage: Any,
    soundness_timeout: float | None = None,
) -> dict[str, dict[str, Any]]:
    """Serialized background job executed by ``GLOBAL_TASK_SCHEDULER``."""
    bundle: dict[str, dict[str, Any]] = {}
    for algo_key in algorithms:
        pretty = ALGORITHM_LABELS.get(algo_key, str(algo_key))
        emit_stage(f"Mining Petri Net ({pretty})…")
        disc = run_discovery_algorithm(
            event_df,
            algo_key,
            noise_threshold=noise_threshold,
        )
        clean_df = disc.pop("clean_df", event_df)

        eval_res: dict[str, Any] | None = None
        if run_evaluation:
            emit_stage(f"Evaluating Soundness & Quality ({pretty})…")
            eval_res = run_model_evaluation(
                clean_df,
                disc["net"],
                disc["initial_marking"],
                disc["final_marking"],
                algorithm_name=str(disc.get("algorithm", pretty)),
                soundness_timeout=soundness_timeout,
            )
        disc["evaluation"] = eval_res
        bundle[algo_key] = disc
        del clean_df
        gc.collect()
    return bundle


class _PetriNetGraphView(QGraphicsView):
    """Zoomable, pannable QGraphicsView with subtle FluxMine dot-grid canvas."""

    zoom_changed = Signal(int)

    def __init__(self, scene: QGraphicsScene, parent: QWidget | None = None) -> None:
        super().__init__(scene, parent)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._zoom_pct = 100

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802
        pal = get_theme_palette()
        painter.fillRect(rect, QColor(pal["canvas"]))
        grid = 24
        left = int(math.floor(rect.left() / grid) * grid)
        top = int(math.floor(rect.top() / grid) * grid)
        painter.setPen(QPen(QColor(pal["canvas_dot"]), 1.4))
        points: list[QPointF] = []
        x = left
        while x < rect.right():
            y = top
            while y < rect.bottom():
                points.append(QPointF(float(x), float(y)))
                y += grid
            x += grid
        if points:
            painter.drawPoints(QPolygonF(points))

    def zoom_percent(self) -> int:
        return self._zoom_pct

    def set_zoom_percent(self, pct: int) -> None:
        clamped = max(15, min(300, int(pct)))
        self._zoom_pct = clamped
        self.resetTransform()
        scale = clamped / 100.0
        self.scale(scale, scale)

    def fit_scene(self) -> int:
        bounds = self.scene().itemsBoundingRect()
        if bounds.isNull() or bounds.width() <= 0 or bounds.height() <= 0:
            self.set_zoom_percent(100)
            return 100
        padded = bounds.adjusted(-44.0, -44.0, 44.0, 44.0)
        self.fitInView(padded, Qt.AspectRatioMode.KeepAspectRatio)
        scale = self.transform().m11()
        pct = max(15, min(300, int(round(scale * 100.0))))
        self._zoom_pct = pct
        self.zoom_changed.emit(pct)
        return pct

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = 12 if event.angleDelta().y() > 0 else -12
        new_pct = max(15, min(300, self._zoom_pct + delta))
        if new_pct != self._zoom_pct:
            self.set_zoom_percent(new_pct)
            self.zoom_changed.emit(new_pct)
        event.accept()


def _boundary_point(node: dict[str, Any], target: QPointF) -> QPointF:
    """Compute exact intersection of the ray (node center -> target) with node shape."""
    cx, cy = float(node["x"]), float(node["y"])
    dx = target.x() - cx
    dy = target.y() - cy
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return QPointF(cx, cy)

    if node["kind"] == "place":
        radius = float(node["width"]) / 2.0 + 1.5
        return QPointF(cx + (dx / dist) * radius, cy + (dy / dist) * radius)

    hw = float(node["width"]) / 2.0 + 1.5
    hh = float(node["height"]) / 2.0 + 1.5
    tx = hw / abs(dx) if abs(dx) > 1e-6 else float("inf")
    ty = hh / abs(dy) if abs(dy) > 1e-6 else float("inf")
    t = min(tx, ty)
    return QPointF(cx + dx * t, cy + dy * t)


def _format_duration_ms(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    sec = float(seconds)
    if sec < 1.0:
        return f"{sec * 1000.0:.1f} ms"
    return f"{sec:.3f} s"


class PetriNetPage(QWidget):
    """FluxMine Tahap 2 Petri Net Discovery, Visualization & Model Evaluation tab."""

    discovery_completed = Signal(dict)
    toast_requested = Signal(str, str, str)  # variant, title, description

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Petri Net")

        self.event_df: pd.DataFrame | None = None
        self._results_by_algo: dict[str, dict[str, Any]] = {}
        self._active_algo_key: str = ALGO_INDUCTIVE
        self._active_layout: dict[str, Any] | None = None
        self._orientation: str = "LR"
        self._search_text: str = ""
        self._show_silent: bool = True
        self._show_place_labels: bool = False
        self._is_running: bool = False

        self._build_ui()
        self._on_algorithm_changed()
        self.refresh_theme()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)

        # ================================================= LEFT: PETRI CANVAS
        left_pane = QWidget(splitter)
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        # Top canvas strip: Live Model Badge + Search + Export PNG/SVG
        top_strip = QFrame(left_pane)
        top_strip.setObjectName("discoSubBar")
        ts_layout = QHBoxLayout(top_strip)
        ts_layout.setContentsMargins(14, 7, 14, 7)
        ts_layout.setSpacing(10)

        self.lbl_live_badge = QLabel()
        self.lbl_live_badge.setTextFormat(Qt.TextFormat.RichText)
        ts_layout.addWidget(self.lbl_live_badge)

        self.inline_loader = InlineLoader("Mining Petri Net...", top_strip)
        self.inline_loader.hide()
        ts_layout.addWidget(self.inline_loader)

        ts_layout.addStretch(1)

        self.txt_search = make_disco_search("Search transition / activity...")
        self.txt_search.setFixedWidth(210)
        self.txt_search.textChanged.connect(self._on_search_changed)
        ts_layout.addWidget(self.txt_search)

        self.btn_export_png = QPushButton("Export PNG")
        self.btn_export_png.setObjectName("toolbarBtn")
        self.btn_export_png.setEnabled(False)
        self.btn_export_png.setToolTip("Export full Petri net diagram to high-DPI PNG")
        self.btn_export_png.clicked.connect(lambda: self.export_png())
        ts_layout.addWidget(self.btn_export_png)

        self.btn_export_svg = QPushButton("Export SVG")
        self.btn_export_svg.setObjectName("toolbarBtn")
        self.btn_export_svg.setEnabled(False)
        self.btn_export_svg.setToolTip("Export full Petri net diagram to vector SVG")
        self.btn_export_svg.clicked.connect(lambda: self.export_svg())
        ts_layout.addWidget(self.btn_export_svg)

        left_layout.addWidget(top_strip)

        # Low-RAM Guard Banner (shown for >100k events like BPIC17)
        self.large_log_toast = StatusToast(
            variant="warning",
            title="Low-RAM Guard Active",
            description="",
            dismissible=True,
            parent=left_pane,
        )
        self.large_log_toast.setMaximumWidth(9999)
        self.large_log_toast.hide()
        self._large_toast_wrap = QWidget(left_pane)
        ltw_lay = QHBoxLayout(self._large_toast_wrap)
        ltw_lay.setContentsMargins(14, 8, 14, 0)
        ltw_lay.addWidget(self.large_log_toast)
        self._large_toast_wrap.hide()
        self.large_log_toast.closed.connect(self._large_toast_wrap.hide)
        left_layout.addWidget(self._large_toast_wrap)

        # Central stack: EmptyErrorState | Loading ProcessProgress | Live QGraphicsView
        self.canvas_stack = QStackedWidget(left_pane)

        # Page 0: Empty / Error State
        empty_wrap = QWidget()
        ew_lay = QVBoxLayout(empty_wrap)
        ew_lay.setContentsMargins(36, 36, 36, 36)
        ew_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_state = EmptyErrorState(
            state_type="empty",
            title="Ready to Discover Petri Net",
            description=(
                "Load an event log (Sepsis or BPIC17), choose Alpha Miner or "
                "Inductive Miner on the right inspector, and generate the model."
            ),
            button_label="Generate Petri Net",
            parent=empty_wrap,
        )
        self.empty_state.action_clicked.connect(self.run_selected_discovery)
        ew_lay.addWidget(self.empty_state)
        self.canvas_stack.addWidget(empty_wrap)

        # Page 1: ProcessProgress Card
        loading_wrap = QWidget()
        lw_lay = QVBoxLayout(loading_wrap)
        lw_lay.setContentsMargins(36, 36, 36, 36)
        lw_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress_card = ProcessProgress(
            title="Mining Petri Net Model…",
            subtitle="Preparing event log and running discovery algorithm…",
            progress=None,
            cancellable=False,
            parent=loading_wrap,
        )
        lw_lay.addWidget(self.progress_card)
        self.canvas_stack.addWidget(loading_wrap)

        # Page 2: Interactive Petri Net QGraphicsView
        self.scene = QGraphicsScene(self)
        self.view = _PetriNetGraphView(self.scene, left_pane)
        self.view.zoom_changed.connect(self._sync_zoom_slider)
        self.canvas_stack.addWidget(self.view)

        self.canvas_stack.setCurrentIndex(0)
        left_layout.addWidget(self.canvas_stack, 1)

        # Bottom FluxMine Petri Toolbar (Horizontal|Vertical, Zoom, Fit, Legend)
        self.bottom_bar = QFrame(left_pane)
        self.bottom_bar.setObjectName("discoFooter")
        bb_layout = QHBoxLayout(self.bottom_bar)
        bb_layout.setContentsMargins(14, 7, 14, 7)
        bb_layout.setSpacing(10)

        self.orient_toggle = DiscoSegmentedToggle(
            [("LR", "Horizontal"), ("TB", "Vertical")]
        )
        self.orient_toggle.changed.connect(self._on_orientation_changed)
        bb_layout.addWidget(self.orient_toggle)

        btn_zoom_out = QPushButton("−")
        btn_zoom_out.setObjectName("toolbarBtn")
        btn_zoom_out.setFixedWidth(28)
        btn_zoom_out.clicked.connect(lambda: self._step_zoom(-15))
        bb_layout.addWidget(btn_zoom_out)

        self.slider_zoom = QSlider(Qt.Orientation.Horizontal)
        self.slider_zoom.setRange(15, 300)
        self.slider_zoom.setValue(100)
        self.slider_zoom.setFixedWidth(110)
        self.slider_zoom.valueChanged.connect(self._on_zoom_slider)
        bb_layout.addWidget(self.slider_zoom)

        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setFixedWidth(38)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bb_layout.addWidget(self.lbl_zoom)

        btn_zoom_in = QPushButton("+")
        btn_zoom_in.setObjectName("toolbarBtn")
        btn_zoom_in.setFixedWidth(28)
        btn_zoom_in.clicked.connect(lambda: self._step_zoom(15))
        bb_layout.addWidget(btn_zoom_in)

        self.btn_fit = QPushButton("Fit")
        self.btn_fit.setObjectName("toolbarBtn")
        self.btn_fit.setEnabled(False)
        self.btn_fit.clicked.connect(self.fit_view)
        bb_layout.addWidget(self.btn_fit)

        bb_layout.addStretch(1)

        # Compact inline notation legend
        legend_html = (
            '<span style="color:#C2FF3D; font-weight:800;">●</span> Initial &nbsp;·&nbsp; '
            '<span style="color:#8E9299;">○</span> Place &nbsp;·&nbsp; '
            '<span style="color:#C2FF3D;">▮</span> Activity &nbsp;·&nbsp; '
            '<span style="color:#8E9299;">τ</span> Silent &nbsp;·&nbsp; '
            '<span style="color:#55DB8A; font-weight:800;">◎</span> Final'
        )
        self.lbl_legend = QLabel(legend_html)
        self.lbl_legend.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_legend.setStyleSheet("font-size: 11px; color: #8E9299;")
        bb_layout.addWidget(self.lbl_legend)

        left_layout.addWidget(self.bottom_bar)
        splitter.addWidget(left_pane)

        # ============================================ RIGHT: PETRI INSPECTOR
        self.right_scroll = QScrollArea(splitter)
        self.right_scroll.setWidgetResizable(True)
        self.right_scroll.setMinimumWidth(315)
        self.right_scroll.setMaximumWidth(400)
        self.right_scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.right_inner = QFrame()
        self.right_inner.setObjectName("fluxInspector")
        r_layout = QVBoxLayout(self.right_inner)
        r_layout.setContentsMargins(14, 14, 14, 14)
        r_layout.setSpacing(12)

        # Inspector Heading ("CONFIGURATION / Petri Net Generator")
        lbl_cfg = QLabel("CONFIGURATION")
        lbl_cfg.setStyleSheet(
            "font-size: 9px; font-weight: 700; letter-spacing: 1.2px; color: #646970;"
        )
        lbl_gen_title = QLabel("Petri Net Generator")
        lbl_gen_title.setStyleSheet("font-size: 16px; font-weight: 700;")
        r_layout.addWidget(lbl_cfg)
        r_layout.addWidget(lbl_gen_title)

        # ------------------------------------ CARD 01: DISCOVERY ALGORITHM
        card1 = QFrame()
        card1.setObjectName("fluxCard")
        c1 = QVBoxLayout(card1)
        c1.setContentsMargins(12, 12, 12, 12)
        c1.setSpacing(9)

        c1.addWidget(self._section_header("01", "Discovery algorithm"))

        lbl_alg = QLabel("ALGORITHM")
        lbl_alg.setStyleSheet("font-size: 9px; font-weight: 700; letter-spacing: 0.9px; color: #8E9299;")
        c1.addWidget(lbl_alg)

        self.combo_algo = QComboBox()
        self.combo_algo.addItem("Inductive Miner (noise_threshold=0.0)", ALGO_INDUCTIVE)
        self.combo_algo.addItem("Alpha Miner (Default)", ALGO_ALPHA)
        self.combo_algo.addItem("Heuristics Miner (PM4Py default)", ALGO_HEURISTICS)
        self.combo_algo.currentIndexChanged.connect(self._on_algorithm_changed)
        c1.addWidget(self.combo_algo)

        # Alpha parameter pill
        self.lbl_param_alpha = QLabel("Parameters: Default (parameter-free)")
        self.lbl_param_alpha.setWordWrap(True)
        self.lbl_param_alpha.setStyleSheet(
            "background: #253018; border: 1px solid #3C4D25; border-radius: 7px; "
            "padding: 5px 9px; color: #C2FF3D; font-size: 11px; font-weight: 600;"
        )
        c1.addWidget(self.lbl_param_alpha)

        # Inductive noise_threshold slider + spinbox
        self.param_im_box = QWidget()
        im_v = QVBoxLayout(self.param_im_box)
        im_v.setContentsMargins(0, 0, 0, 0)
        im_v.setSpacing(5)
        nt_hdr = QHBoxLayout()
        lbl_nt = QLabel("Noise threshold")
        lbl_nt.setStyleSheet("font-size: 11px; font-weight: 600;")
        self.spin_noise = QDoubleSpinBox()
        self.spin_noise.setRange(0.0, 1.0)
        self.spin_noise.setSingleStep(0.05)
        self.spin_noise.setDecimals(2)
        self.spin_noise.setValue(0.0)
        self.spin_noise.setFixedWidth(64)
        self.spin_noise.valueChanged.connect(self._on_noise_spin_changed)
        nt_hdr.addWidget(lbl_nt, 1)
        nt_hdr.addWidget(self.spin_noise)
        im_v.addLayout(nt_hdr)

        self.slider_noise = QSlider(Qt.Orientation.Horizontal)
        self.slider_noise.setRange(0, 100)
        self.slider_noise.setValue(0)
        self.slider_noise.valueChanged.connect(self._on_noise_slider_changed)
        im_v.addWidget(self.slider_noise)

        nt_scale = QHBoxLayout()
        lbl_0 = QLabel("0.00")
        lbl_0.setStyleSheet("font-size: 9px; color: #646970;")
        lbl_1 = QLabel("1.00")
        lbl_1.setStyleSheet("font-size: 9px; color: #646970;")
        nt_scale.addWidget(lbl_0)
        nt_scale.addStretch(1)
        nt_scale.addWidget(lbl_1)
        im_v.addLayout(nt_scale)
        c1.addWidget(self.param_im_box)

        # FluxMine Toggle Switches
        self.chk_show_silent = FluxToggleSwitch(True)
        self.chk_show_silent.toggled.connect(self._on_show_silent_toggled)
        c1.addLayout(self._toggle_row("Show Silent Transitions (τ)", self.chk_show_silent))

        self.chk_place_labels = FluxToggleSwitch(False)
        self.chk_place_labels.toggled.connect(self._on_place_labels_toggled)
        c1.addLayout(self._toggle_row("Show Place IDs", self.chk_place_labels))

        self.chk_evaluate = FluxToggleSwitch(True)
        c1.addLayout(self._toggle_row("Evaluate Soundness & Metrics", self.chk_evaluate))

        # Action CTAs
        self.btn_discover = QPushButton("Generate Petri Net")
        self.btn_discover.setObjectName("primaryActionBtn")
        self.btn_discover.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_discover.setEnabled(False)
        self.btn_discover.clicked.connect(self.run_selected_discovery)
        c1.addWidget(self.btn_discover)

        self.btn_compare = QPushButton("Compare Alpha vs Inductive vs Heuristics")
        self.btn_compare.setObjectName("toolbarBtn")
        self.btn_compare.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_compare.setEnabled(False)
        self.btn_compare.clicked.connect(self.run_compare_both)
        c1.addWidget(self.btn_compare)

        r_layout.addWidget(card1)

        # ------------------------------------ CARD 02: MODEL QUALITY METRICS
        card2 = QFrame()
        card2.setObjectName("fluxCard")
        c2 = QVBoxLayout(card2)
        c2.setContentsMargins(12, 12, 12, 12)
        c2.setSpacing(8)

        c2.addWidget(self._section_header("02", "Model quality metrics"))

        ring_grid = QGridLayout()
        ring_grid.setSpacing(8)
        self.ring_fitness = FluxQualityRing("Fitness", "#55DB8A", card2)
        self.ring_precision = FluxQualityRing("Precision", "#C2FF3D", card2)
        self.ring_generalization = FluxQualityRing("Generalization", "#68DB9B", card2)
        self.ring_simplicity = FluxQualityRing("Simplicity", "#A9DC49", card2)
        ring_grid.addWidget(self.ring_fitness, 0, 0)
        ring_grid.addWidget(self.ring_precision, 0, 1)
        ring_grid.addWidget(self.ring_generalization, 1, 0)
        ring_grid.addWidget(self.ring_simplicity, 1, 1)
        c2.addLayout(ring_grid)

        self.lbl_eval_time = QLabel("Evaluation time: —")
        self.lbl_eval_time.setStyleSheet("font-size: 10px; color: #8E9299;")
        c2.addWidget(self.lbl_eval_time)

        self.lbl_eval_notes = QLabel("")
        self.lbl_eval_notes.setWordWrap(True)
        self.lbl_eval_notes.hide()
        c2.addWidget(self.lbl_eval_notes)

        r_layout.addWidget(card2)

        # ------------------------------------ CARD 03: NET STRUCTURE & SOUNDNESS
        card3 = QFrame()
        card3.setObjectName("fluxCard")
        c3 = QVBoxLayout(card3)
        c3.setContentsMargins(12, 12, 12, 12)
        c3.setSpacing(7)

        c3.addWidget(self._section_header("03", "Net structure & soundness"))

        self._struct_labels: dict[str, QLabel] = {}
        for key, caption in (
            ("places", "Places"),
            ("transitions", "Transitions (visible)"),
            ("silent", "Silent transitions (τ)"),
            ("arcs", "Arcs"),
            ("time", "Discovery time"),
            ("im", "Initial marking"),
            ("fm", "Final marking"),
        ):
            row = QHBoxLayout()
            l_cap = QLabel(caption)
            l_cap.setStyleSheet("font-size: 11px; color: #8E9299;")
            l_val = QLabel("—")
            l_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            l_val.setStyleSheet("font-size: 11px; font-weight: 700;")
            row.addWidget(l_cap, 1)
            row.addWidget(l_val)
            c3.addLayout(row)
            self._struct_labels[key] = l_val

        self.lbl_soundness_badge = QLabel("Not evaluated yet")
        self.lbl_soundness_badge.setWordWrap(True)
        c3.addWidget(self.lbl_soundness_badge)

        r_layout.addWidget(card3)

        # ------------------------------------ CARD 04: ALPHA VS INDUCTIVE TABLE
        card4 = QFrame()
        card4.setObjectName("fluxCard")
        c4 = QVBoxLayout(card4)
        c4.setContentsMargins(12, 12, 12, 12)
        c4.setSpacing(6)

        cmp_hdr = QHBoxLayout()
        cmp_hdr.addWidget(self._section_header("04", "Comparison"), 1)
        self.btn_export_cmp_csv = QPushButton("Export CSV")
        self.btn_export_cmp_csv.setObjectName("toolbarBtn")
        self.btn_export_cmp_csv.setEnabled(False)
        self.btn_export_cmp_csv.clicked.connect(lambda: self.export_results())
        cmp_hdr.addWidget(self.btn_export_cmp_csv)
        c4.addLayout(cmp_hdr)

        self.cmp_table = QTableWidget(0, 4, card4)
        self.cmp_table.setHorizontalHeaderLabels(["Algorithm", "Time", "Sound", "Fit / Prec"])
        self.cmp_table.verticalHeader().setVisible(False)
        self.cmp_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.cmp_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.cmp_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.cmp_table.setMaximumHeight(112)
        self.cmp_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            self.cmp_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        self.cmp_table.itemSelectionChanged.connect(self._on_comparison_row_selected)
        c4.addWidget(self.cmp_table)

        self.lbl_backend_hint = QLabel("")
        self.lbl_backend_hint.setWordWrap(True)
        self.lbl_backend_hint.setStyleSheet("font-size: 9px; color: #646970;")
        c4.addWidget(self.lbl_backend_hint)

        r_layout.addWidget(card4)
        r_layout.addStretch(1)

        self.right_scroll.setWidget(self.right_inner)
        splitter.addWidget(self.right_scroll)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)

        self._update_live_badge("No model yet", None)

    @staticmethod
    def _section_header(num: str, title: str) -> QLabel:
        lbl = QLabel(
            f'<span style="color:#C2FF3D; font-weight:800; font-family:Consolas,monospace;">{num}</span>'
            f'&nbsp;&nbsp;<span style="font-size:12px; font-weight:700;">{title}</span>'
        )
        lbl.setTextFormat(Qt.TextFormat.RichText)
        return lbl

    @staticmethod
    def _toggle_row(label: str, toggle: FluxToggleSwitch) -> QHBoxLayout:
        row = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setStyleSheet("font-size: 11px;")
        row.addWidget(lbl, 1)
        row.addWidget(toggle)
        return row

    # ------------------------------------------------------------ PUBLIC API
    def refresh_theme(self) -> None:
        """Re-apply active Dark/Light FluxMine theme to custom painted items."""
        self.empty_state.apply_theme()
        self.progress_card.apply_theme()
        self.inline_loader.apply_theme()
        self.large_log_toast.apply_theme()
        for ring in (
            self.ring_fitness,
            self.ring_precision,
            self.ring_generalization,
            self.ring_simplicity,
        ):
            ring.update()
        self.chk_show_silent.update()
        self.chk_place_labels.update()
        self.chk_evaluate.update()

        pal = get_theme_palette()
        self.lbl_param_alpha.setStyleSheet(
            f"background: {pal['accent_soft']}; border: 1px solid {pal['border_strong']}; "
            f"border-radius: 7px; padding: 5px 9px; color: {pal['accent']}; "
            "font-size: 11px; font-weight: 600;"
        )
        if self._active_layout is not None and self._active_layout.get("nodes"):
            self._render_petri_net()
            self.view.viewport().update()
        res = self.current_result()
        self._populate_evaluation_panel(res.get("evaluation") if res else None)

    def set_event_data(self, event_df: pd.DataFrame | None) -> None:
        self.event_df = event_df
        self._results_by_algo.clear()
        self._active_layout = None
        self._is_running = False
        self.inline_loader.stop()
        self.progress_card.stop()
        self.cmp_table.setRowCount(0)
        self.btn_export_cmp_csv.setEnabled(False)
        self.btn_export_png.setEnabled(False)
        self.btn_export_svg.setEnabled(False)
        self.btn_fit.setEnabled(False)
        self._reset_inspector_panels()

        has_data = event_df is not None and not event_df.empty
        self.btn_discover.setEnabled(has_data)
        self.btn_compare.setEnabled(has_data)

        if not has_data:
            self._large_toast_wrap.hide()
            self._update_live_badge("No dataset loaded", None)
            self.empty_state.set_state(
                "empty",
                "No Event Log Loaded",
                "Import a .xes / .xes.gz dataset (Sepsis or BPIC17) or load the Sample Log to generate a Petri Net.",
                "",
            )
            self.canvas_stack.setCurrentIndex(0)
            return

        if len(event_df) > LARGE_LOG_EVAL_THRESHOLD:
            self.chk_evaluate.setChecked(False)
            self.large_log_toast.set_toast(
                "warning",
                f"Low-RAM Guard Active ({len(event_df):,} events)",
                "Discovery runs on the full log. Evaluation is off by default to protect 8 GB RAM laptops — toggle it on anytime.",
            )
            self.large_log_toast.show()
            self._large_toast_wrap.show()
        else:
            self.chk_evaluate.setChecked(True)
            self._large_toast_wrap.hide()

        cases = (
            int(event_df["case:concept:name"].nunique())
            if "case:concept:name" in event_df.columns
            else 0
        )
        acts = (
            int(event_df["concept:name"].nunique())
            if "concept:name" in event_df.columns
            else 0
        )
        self._update_live_badge(f"Ready · {cases:,} cases · {acts} activities", "ok")
        self.empty_state.set_state(
            "empty",
            "Ready to Discover Petri Net",
            f"Loaded {cases:,} cases ({len(event_df):,} events, {acts} unique activities). "
            "Select Alpha Miner or Inductive Miner and click 'Generate Petri Net'.",
            "Generate Petri Net",
        )
        self.canvas_stack.setCurrentIndex(0)

    def current_result(self) -> dict[str, Any] | None:
        return self._results_by_algo.get(self._active_algo_key)

    def current_layout(self) -> dict[str, Any] | None:
        return self._active_layout

    def run_selected_discovery(self) -> None:
        algo_key = str(self.combo_algo.currentData() or ALGO_INDUCTIVE)
        self._start_worker([algo_key], target_active=algo_key)

    def run_compare_both(self) -> None:
        target = str(self.combo_algo.currentData() or ALGO_INDUCTIVE)
        self._start_worker(
            [ALGO_ALPHA, ALGO_HEURISTICS, ALGO_INDUCTIVE], target_active=target
        )

    def fit_view(self) -> int:
        return self.view.fit_scene()

    def export_png(self, output_path: str | Path | None = None) -> Path | None:
        if self._active_layout is None or not self._active_layout.get("nodes"):
            if self.isVisible():
                self.toast_requested.emit(
                    "warning", "Nothing to Export", "Generate a Petri Net before exporting PNG."
                )
            return None

        target: str | Path | None = output_path
        if target is None:
            res = self.current_result() or {}
            slug = sanitize_filename_component(f"petri_net_{res.get('algorithm', 'model')}")
            chosen, _ = QFileDialog.getSaveFileName(
                self,
                "Export Petri Net as PNG",
                f"{slug}.png",
                "PNG Image (*.png)",
            )
            if not chosen:
                return None
            target = chosen

        try:
            pal = get_theme_palette()
            saved = export_scene_to_png(self.scene, target, background=pal["canvas"])
            if self.isVisible():
                self.toast_requested.emit("success", "PNG Exported", str(saved))
            return saved
        except Exception as exc:  # noqa: BLE001
            if self.isVisible():
                self.toast_requested.emit("error", "Export PNG Failed", str(exc))
            return None

    def export_svg(self, output_path: str | Path | None = None) -> Path | None:
        if self._active_layout is None or not self._active_layout.get("nodes"):
            if self.isVisible():
                self.toast_requested.emit(
                    "warning", "Nothing to Export", "Generate a Petri Net before exporting SVG."
                )
            return None

        target: str | Path | None = output_path
        if target is None:
            res = self.current_result() or {}
            slug = sanitize_filename_component(f"petri_net_{res.get('algorithm', 'model')}")
            chosen, _ = QFileDialog.getSaveFileName(
                self,
                "Export Petri Net as SVG",
                f"{slug}.svg",
                "SVG Vector Graphic (*.svg)",
            )
            if not chosen:
                return None
            target = chosen

        try:
            res = self.current_result() or {}
            pal = get_theme_palette()
            saved = export_scene_to_svg(
                self.scene,
                target,
                background=pal["canvas"],
                title=f"FluxMine Petri Net ({res.get('algorithm', 'Model')})",
            )
            if self.isVisible():
                self.toast_requested.emit("success", "SVG Vector Exported", str(saved))
            return saved
        except Exception as exc:  # noqa: BLE001
            if self.isVisible():
                self.toast_requested.emit("error", "Export SVG Failed", str(exc))
            return None

    def export_results(self, output_path: str | Path | None = None) -> Path | None:
        """Export discovered model summary & evaluation metrics to CSV."""
        if not self._results_by_algo:
            if self.isVisible():
                self.toast_requested.emit(
                    "warning", "No Evaluation Data", "Generate a Petri Net before exporting CSV."
                )
            return None

        rows: list[dict[str, Any]] = []
        for algo_key in (ALGO_ALPHA, ALGO_HEURISTICS, ALGO_INDUCTIVE):
            res = self._results_by_algo.get(algo_key)
            if not res:
                continue
            layout_info = compute_petri_net_layout(
                res["net"],
                res["initial_marking"],
                res["final_marking"],
                orientation=self._orientation,
            )
            st = layout_info["stats"]
            ev = res.get("evaluation") or {}
            mets = ev.get("metrics") or {}
            rows.append(
                {
                    "algorithm": res.get("algorithm", algo_key),
                    "parameters": str(res.get("parameters", {})),
                    "discovery_time_sec": round(float(res.get("discovery_time", 0.0)), 6),
                    "case_count": res.get("case_count", 0),
                    "event_count": res.get("event_count", 0),
                    "places": st["place_count"],
                    "transitions_total": st["transition_count"],
                    "transitions_visible": st["visible_transition_count"],
                    "transitions_silent_tau": st["silent_transition_count"],
                    "arcs": st["arc_count"],
                    "initial_marking": st["initial_marking_text"],
                    "final_marking": st["final_marking_text"],
                    "soundness": ev.get("soundness_status", "Not evaluated"),
                    "soundness_reason": ev.get("soundness_reason", ""),
                    "fitness": (mets.get("fitness") or {}).get("display", "N/A"),
                    "fitness_reason": (mets.get("fitness") or {}).get("reason") or "",
                    "precision": (mets.get("precision") or {}).get("display", "N/A"),
                    "precision_reason": (mets.get("precision") or {}).get("reason") or "",
                    "generalization": (mets.get("generalization") or {}).get("display", "N/A"),
                    "generalization_reason": (mets.get("generalization") or {}).get("reason") or "",
                    "simplicity": (mets.get("simplicity") or {}).get("display", "N/A"),
                    "simplicity_reason": (mets.get("simplicity") or {}).get("reason") or "",
                }
            )

        target: str | Path | None = output_path
        if target is None:
            chosen, _ = QFileDialog.getSaveFileName(
                self,
                "Export Discovery & Evaluation Summary (CSV)",
                "petri_net_evaluation_summary.csv",
                "CSV Files (*.csv)",
            )
            if not chosen:
                return None
            target = chosen

        try:
            saved = export_rows_to_csv(rows, target)
            if self.isVisible():
                self.toast_requested.emit("success", "CSV Exported", str(saved))
            return saved
        except Exception as exc:  # noqa: BLE001
            if self.isVisible():
                self.toast_requested.emit("error", "Export CSV Failed", str(exc))
            return None

    # ------------------------------------------------------------ INTERNALS
    def _start_worker(self, algorithms: list[str], *, target_active: str) -> None:
        if self.event_df is None or self.event_df.empty or self._is_running:
            return

        self._is_running = True
        self._active_algo_key = target_active
        self.btn_discover.setEnabled(False)
        self.btn_compare.setEnabled(False)
        self.inline_loader.start("Mining Petri Net...")
        self.progress_card.set_content(
            "Mining Petri Net Model…",
            "Queued on Python load-balancer…",
            None,
        )
        self.canvas_stack.setCurrentIndex(1)
        self._update_live_badge("Computing model…", "busy")

        df_ref = self.event_df
        algos = list(algorithms)
        noise_val = float(self.spin_noise.value())
        do_eval = bool(self.chk_evaluate.isChecked())
        timeout_val = getattr(self, "_soundness_timeout", GUI_SOUNDNESS_TIMEOUT)

        GLOBAL_TASK_SCHEDULER.submit(
            "petri_net_discovery",
            lambda emit_stage: _run_discovery_and_eval_job(
                df_ref,
                algos,
                noise_threshold=noise_val,
                run_evaluation=do_eval,
                emit_stage=emit_stage,
                soundness_timeout=timeout_val,
            ),
            on_success=self._on_worker_completed,
            on_error=self._on_worker_failed,
            on_stage=self._on_worker_stage,
            accepts_stage_cb=True,
            high_priority=True,
        )

    def _on_worker_stage(self, msg: str) -> None:
        self.inline_loader.start(msg)
        self.progress_card.set_content(subtitle=msg, progress=None)
        self._update_live_badge(msg, "busy")

    def _on_worker_completed(self, bundle: dict[str, dict[str, Any]]) -> None:
        self._finish_running_state()
        self._results_by_algo.update(bundle)
        if self._active_algo_key not in self._results_by_algo:
            self._active_algo_key = next(iter(bundle.keys()))

        self._refresh_comparison_table()
        self._display_algorithm_result(self._active_algo_key)

        res = self._results_by_algo[self._active_algo_key]
        ev = res.get("evaluation") or {}
        sound_str = ev.get("soundness_status", "")
        badge_txt = f"DISCOVERED MODEL · {res['algorithm']}" + (
            f" · {sound_str}" if sound_str else ""
        )
        self._update_live_badge(badge_txt, "ok")
        self.toast_requested.emit(
            "success",
            f"{res['algorithm']} Completed",
            f"Discovered in {_format_duration_ms(res.get('discovery_time'))}.",
        )
        self.discovery_completed.emit(dict(self._results_by_algo))

    def _on_worker_failed(self, err_msg: str) -> None:
        self._finish_running_state()
        self._update_live_badge("Discovery error", "err")
        self.empty_state.set_state(
            "error",
            "Discovery Failed",
            err_msg,
            "Retry Discovery",
        )
        self.canvas_stack.setCurrentIndex(0)
        self.toast_requested.emit("error", "Process Discovery Failed", err_msg)

    def _finish_running_state(self) -> None:
        self._is_running = False
        self.inline_loader.stop()
        self.progress_card.stop()
        has_data = self.event_df is not None and not self.event_df.empty
        self.btn_discover.setEnabled(has_data)
        self.btn_compare.setEnabled(has_data)

    def _display_algorithm_result(self, algo_key: str) -> None:
        res = self._results_by_algo.get(algo_key)
        if not res:
            return
        self._active_algo_key = algo_key
        self._active_layout = compute_petri_net_layout(
            res["net"],
            res["initial_marking"],
            res["final_marking"],
            orientation=self._orientation,
        )
        self._render_petri_net()
        self._populate_structure_kpis(res, self._active_layout["stats"])
        self._populate_evaluation_panel(res.get("evaluation"))

        has_nodes = bool(self._active_layout.get("nodes"))
        self.canvas_stack.setCurrentIndex(2 if has_nodes else 0)
        self.btn_fit.setEnabled(has_nodes)
        self.btn_export_png.setEnabled(has_nodes)
        self.btn_export_svg.setEnabled(has_nodes)
        self.btn_export_cmp_csv.setEnabled(bool(self._results_by_algo))

        mod_status = get_module_integration_status()
        self.lbl_backend_hint.setText(
            f"Engine: {res.get('source_module', mod_status.get(algo_key, ''))}"
        )
        if has_nodes:
            self.fit_view()

    def _populate_structure_kpis(
        self,
        res: dict[str, Any],
        stats: dict[str, Any],
    ) -> None:
        self._struct_labels["places"].setText(f"{stats['place_count']:,}")
        self._struct_labels["transitions"].setText(f"{stats['visible_transition_count']:,}")
        self._struct_labels["silent"].setText(f"{stats['silent_transition_count']:,}")
        self._struct_labels["arcs"].setText(f"{stats['arc_count']:,}")
        self._struct_labels["time"].setText(_format_duration_ms(res.get("discovery_time")))
        self._struct_labels["im"].setText(stats["initial_marking_text"])
        self._struct_labels["fm"].setText(stats["final_marking_text"])

    def _populate_evaluation_panel(self, ev: dict[str, Any] | None) -> None:
        pal = get_theme_palette()
        if not ev:
            self.ring_fitness.reset()
            self.ring_precision.reset()
            self.ring_generalization.reset()
            self.ring_simplicity.reset()
            self.lbl_eval_time.setText("Evaluation time: —")
            self.lbl_soundness_badge.setText("Not evaluated yet")
            self.lbl_soundness_badge.setStyleSheet(
                f"background: {pal['inset']}; border: 1px solid {pal['border']}; "
                f"border-radius: 9px; padding: 8px 10px; font-size: 11px; "
                f"font-weight: 600; color: {pal['text_muted']};"
            )
            self.lbl_eval_notes.hide()
            return

        is_sound = ev.get("is_sound")
        status_txt = str(ev.get("soundness_status", "N/A"))
        sound_reason = str(ev.get("soundness_reason") or "").strip()

        if is_sound is True:
            self.lbl_soundness_badge.setText(f"✓  Sound Workflow Net ({status_txt})")
            self.lbl_soundness_badge.setStyleSheet(
                f"background: {pal['emerald_soft']}; border: 1px solid {pal['emerald']}; "
                f"border-radius: 9px; padding: 8px 10px; font-size: 11px; "
                f"font-weight: 700; color: {pal['emerald']};"
            )
        elif is_sound is False:
            self.lbl_soundness_badge.setText(f"✕  Unsound Workflow Net ({status_txt})")
            self.lbl_soundness_badge.setStyleSheet(
                f"background: {pal['danger_soft']}; border: 1px solid {pal['danger']}; "
                f"border-radius: 9px; padding: 8px 10px; font-size: 11px; "
                f"font-weight: 700; color: {pal['danger']};"
            )
        else:
            self.lbl_soundness_badge.setText(f"!  Soundness: {status_txt}")
            self.lbl_soundness_badge.setStyleSheet(
                f"background: {pal['warning_soft']}; border: 1px solid {pal['warning']}; "
                f"border-radius: 9px; padding: 8px 10px; font-size: 11px; "
                f"font-weight: 700; color: {pal['warning']};"
            )

        metrics = ev.get("metrics") or {}
        for key, ring in (
            ("fitness", self.ring_fitness),
            ("precision", self.ring_precision),
            ("generalization", self.ring_generalization),
            ("simplicity", self.ring_simplicity),
        ):
            m = metrics.get(key) or {}
            ring.set_metric(m.get("value"), str(m.get("display", "N/A")), m.get("reason"))

        self.lbl_eval_time.setText(
            f"Evaluation time: {_format_duration_ms(ev.get('evaluation_time'))}"
        )

        notes: list[str] = []
        if is_sound is not True and sound_reason:
            notes.append(f"• Soundness: {sound_reason}")
        for key, label in (
            ("fitness", "Fitness"),
            ("precision", "Precision"),
            ("generalization", "Generalization"),
            ("simplicity", "Simplicity"),
        ):
            m = metrics.get(key) or {}
            if m.get("value") is None and m.get("reason"):
                notes.append(f"• {label} (N/A): {m['reason']}")

        if notes:
            self.lbl_eval_notes.setStyleSheet(
                f"background: {pal['warning_soft']}; border: 1px solid {pal['warning']}; "
                f"border-radius: 8px; padding: 7px 9px; color: {pal['warning']}; font-size: 10px;"
            )
            self.lbl_eval_notes.setText("\n".join(notes))
            self.lbl_eval_notes.show()
        else:
            self.lbl_eval_notes.hide()

    def _refresh_comparison_table(self) -> None:
        self.cmp_table.blockSignals(True)
        self.cmp_table.setRowCount(0)
        ordered_keys = [
            k
            for k in (ALGO_ALPHA, ALGO_HEURISTICS, ALGO_INDUCTIVE)
            if k in self._results_by_algo
        ]
        for row_idx, algo_key in enumerate(ordered_keys):
            res = self._results_by_algo[algo_key]
            ev = res.get("evaluation") or {}
            mets = ev.get("metrics") or {}
            self.cmp_table.insertRow(row_idx)

            it_algo = QTableWidgetItem(str(res.get("algorithm", algo_key)))
            it_algo.setData(Qt.ItemDataRole.UserRole, algo_key)
            it_time = QTableWidgetItem(_format_duration_ms(res.get("discovery_time")))
            it_sound = QTableWidgetItem(str(ev.get("soundness_status", "—")))
            fit_disp = (mets.get("fitness") or {}).get("display", "—")
            prec_disp = (mets.get("precision") or {}).get("display", "—")
            it_fp = QTableWidgetItem(f"{fit_disp} / {prec_disp}")

            for col, item in enumerate((it_algo, it_time, it_sound, it_fp)):
                self.cmp_table.setItem(row_idx, col, item)
            if algo_key == self._active_algo_key:
                self.cmp_table.selectRow(row_idx)
        self.cmp_table.blockSignals(False)

    def _on_comparison_row_selected(self) -> None:
        rows = self.cmp_table.selectionModel().selectedRows()
        if not rows:
            return
        item = self.cmp_table.item(rows[0].row(), 0)
        if item is None:
            return
        algo_key = item.data(Qt.ItemDataRole.UserRole)
        if algo_key and algo_key in self._results_by_algo and algo_key != self._active_algo_key:
            self._display_algorithm_result(str(algo_key))

    def _reset_inspector_panels(self) -> None:
        for lbl in self._struct_labels.values():
            lbl.setText("—")
        self._populate_evaluation_panel(None)
        self.lbl_backend_hint.setText("")

    # -------------------------------------------------------- SCENE RENDERING
    def _render_petri_net(self) -> None:
        self.scene.clear()
        if not self._active_layout or not self._active_layout.get("nodes"):
            return

        nodes: dict[str, dict[str, Any]] = self._active_layout["nodes"]
        edges: list[dict[str, Any]] = self._active_layout["edges"]
        query = self._search_text.strip().lower()
        hidden_ids = {
            nid for nid, n in nodes.items() if (not self._show_silent and n["is_silent"])
        }

        for edge in edges:
            if edge["source_id"] in hidden_ids or edge["target_id"] in hidden_ids:
                continue
            self._draw_arc(nodes[edge["source_id"]], nodes[edge["target_id"]], edge)

        for nid, node in nodes.items():
            if nid in hidden_ids:
                continue
            if node["kind"] == "place":
                self._draw_place(node)
            else:
                self._draw_transition(node, query=query)

        bounds = self.scene.itemsBoundingRect()
        if not bounds.isNull():
            self.scene.setSceneRect(bounds.adjusted(-64.0, -64.0, 64.0, 64.0))

    def _draw_arc(
        self,
        src: dict[str, Any],
        dst: dict[str, Any],
        edge: dict[str, Any],
    ) -> None:
        pal = get_theme_palette()
        is_dark = pal["name"] == "dark"
        c1 = QPointF(float(src["x"]), float(src["y"]))
        c2 = QPointF(float(dst["x"]), float(dst["y"]))
        is_back = bool(edge.get("is_back_edge"))
        is_bidir = bool(edge.get("is_bidirectional"))
        weight = int(edge.get("weight", 1))

        path = QPainterPath()
        dx, dy = c2.x() - c1.x(), c2.y() - c1.y()
        dist = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / dist, dx / dist

        if is_back:
            span = max(56.0, min(170.0, dist * 0.28 + 44.0))
            ctrl_mid = (
                QPointF((c1.x() + c2.x()) / 2.0, min(c1.y(), c2.y()) - span)
                if self._orientation == "LR"
                else QPointF(max(c1.x(), c2.x()) + span, (c1.y() + c2.y()) / 2.0)
            )
            p_start = _boundary_point(src, ctrl_mid)
            p_end = _boundary_point(dst, ctrl_mid)
            ctrl1 = QPointF(
                0.35 * p_start.x() + 0.65 * ctrl_mid.x(),
                0.35 * p_start.y() + 0.65 * ctrl_mid.y(),
            )
            ctrl2 = QPointF(
                0.35 * p_end.x() + 0.65 * ctrl_mid.x(),
                0.35 * p_end.y() + 0.65 * ctrl_mid.y(),
            )
            path.moveTo(p_start)
            path.cubicTo(ctrl1, ctrl2, p_end)
            end_tangent = QPointF(p_end.x() - ctrl2.x(), p_end.y() - ctrl2.y())
            label_pt = path.pointAtPercent(0.5)
        elif is_bidir:
            bow = 26.0
            mid = QPointF(
                (c1.x() + c2.x()) / 2.0 + nx * bow, (c1.y() + c2.y()) / 2.0 + ny * bow
            )
            p_start = _boundary_point(src, mid)
            p_end = _boundary_point(dst, mid)
            path.moveTo(p_start)
            path.quadTo(mid, p_end)
            end_tangent = QPointF(p_end.x() - mid.x(), p_end.y() - mid.y())
            label_pt = path.pointAtPercent(0.5)
        else:
            p_start = _boundary_point(src, c2)
            p_end = _boundary_point(dst, c1)
            if self._orientation == "LR":
                mx = (p_start.x() + p_end.x()) / 2.0
                ctrl1, ctrl2 = QPointF(mx, p_start.y()), QPointF(mx, p_end.y())
            else:
                my = (p_start.y() + p_end.y()) / 2.0
                ctrl1, ctrl2 = QPointF(p_start.x(), my), QPointF(p_end.x(), my)
            path.moveTo(p_start)
            path.cubicTo(ctrl1, ctrl2, p_end)
            end_tangent = QPointF(p_end.x() - ctrl2.x(), p_end.y() - ctrl2.y())
            if math.hypot(end_tangent.x(), end_tangent.y()) < 1e-3:
                end_tangent = QPointF(p_end.x() - p_start.x(), p_end.y() - p_start.y())
            label_pt = path.pointAtPercent(0.5)

        if is_back:
            stroke_color = QColor("#55DB8A" if is_dark else "#059669")
        else:
            stroke_color = QColor("#72787C" if is_dark else "#64748B")

        pen = QPen(stroke_color, 1.6)
        if is_back:
            pen.setStyle(Qt.PenStyle.DashLine)
        arc_item = QGraphicsPathItem(path)
        arc_item.setPen(pen)
        arc_item.setZValue(1)
        arc_item.setToolTip(
            f"Arc: {edge['source_label']} → {edge['target_label']}"
            + (f" (weight={weight})" if weight > 1 else "")
        )
        self.scene.addItem(arc_item)

        angle = math.atan2(end_tangent.y(), end_tangent.x())
        ah_len, ah_spread = 9.0, 0.44
        tip = path.pointAtPercent(1.0)
        p1 = QPointF(
            tip.x() - ah_len * math.cos(angle - ah_spread),
            tip.y() - ah_len * math.sin(angle - ah_spread),
        )
        p2 = QPointF(
            tip.x() - ah_len * math.cos(angle + ah_spread),
            tip.y() - ah_len * math.sin(angle + ah_spread),
        )
        arrow_item = self.scene.addPolygon(
            QPolygonF([tip, p1, p2]), QPen(stroke_color, 1.0), QBrush(stroke_color)
        )
        arrow_item.setZValue(2)

        if weight > 1:
            wt = QGraphicsSimpleTextItem(str(weight))
            wt.setFont(QFont("Inter", 8, QFont.Weight.Bold))
            wt.setBrush(QBrush(QColor(pal["accent"])))
            wb = wt.boundingRect()
            wt.setPos(label_pt.x() - wb.width() / 2.0, label_pt.y() - wb.height() / 2.0)
            wt.setZValue(3)
            self.scene.addItem(wt)

    def _draw_place(self, node: dict[str, Any]) -> None:
        pal = get_theme_palette()
        is_dark = pal["name"] == "dark"
        cx, cy = float(node["x"]), float(node["y"])
        r = float(node["width"]) / 2.0
        rect = QRectF(cx - r, cy - r, 2.0 * r, 2.0 * r)
        is_init = bool(node["is_initial"])
        is_fin = bool(node["is_final"])

        if is_init:
            fill = QBrush(QColor(pal["accent_soft"]))
            border = QPen(QColor(pal["accent"]), 2.3)
        elif is_fin:
            fill = QBrush(QColor(pal["emerald_soft"] if is_dark else pal["danger_soft"]))
            border = QPen(QColor(pal["emerald"] if is_dark else pal["danger"]), 2.2)
        else:
            fill = QBrush(QColor(pal["surface"]))
            border = QPen(QColor("#5A6169" if is_dark else "#64748B"), 1.7)

        circle = QGraphicsEllipseItem(rect)
        circle.setBrush(fill)
        circle.setPen(border)
        circle.setZValue(5)

        tip_lines = [
            f"Place: {node['name']}",
            f"Incoming arcs: {node['in_degree']}  ·  Outgoing arcs: {node['out_degree']}",
        ]
        if is_init:
            tip_lines.append(f"Initial Marking (M₀): {node['initial_tokens']} token(s)")
        if is_fin:
            tip_lines.append(f"Final Marking (M_f): {node['final_tokens']} token(s)")
        circle.setToolTip("\n".join(tip_lines))
        self.scene.addItem(circle)

        # Final marking: concentric double-circle (Workflow net standard)
        if is_fin:
            fin_color = pal["emerald"] if is_dark else pal["danger"]
            inner = QGraphicsEllipseItem(rect.adjusted(4.5, 4.5, -4.5, -4.5))
            inner.setBrush(Qt.BrushStyle.NoBrush)
            inner.setPen(QPen(QColor(fin_color), 1.6))
            inner.setZValue(6)
            self.scene.addItem(inner)

        # Initial marking: glowing lime token dot (or token count if > 1)
        if is_init:
            tokens = int(node.get("initial_tokens", 1))
            tok_color = QColor("#C2FF3D" if is_dark else "#059669")
            if tokens == 1:
                tr = 7.0
                dot = QGraphicsEllipseItem(cx - tr, cy - tr, 2.0 * tr, 2.0 * tr)
                dot.setBrush(QBrush(tok_color))
                dot.setPen(QPen(Qt.PenStyle.NoPen))
                dot.setZValue(7)
                self.scene.addItem(dot)
            else:
                tok_txt = QGraphicsSimpleTextItem(str(tokens))
                tok_txt.setFont(QFont("Inter", 10, QFont.Weight.Bold))
                tok_txt.setBrush(QBrush(tok_color))
                tb = tok_txt.boundingRect()
                tok_txt.setPos(cx - tb.width() / 2.0, cy - tb.height() / 2.0)
                tok_txt.setZValue(7)
                self.scene.addItem(tok_txt)

        caption_parts: list[str] = []
        if is_init:
            caption_parts.append("Start")
        if is_fin:
            caption_parts.append("End")
        if self._show_place_labels and node["name"]:
            short_name = node["name"] if len(node["name"]) <= 18 else node["name"][:16] + "…"
            caption_parts.append(short_name)

        if caption_parts:
            cap = QGraphicsSimpleTextItem(" · ".join(caption_parts))
            cap.setFont(
                QFont("Inter", 8, QFont.Weight.Bold if (is_init or is_fin) else QFont.Weight.Normal)
            )
            cap_col = (
                pal["accent"]
                if is_init
                else ((pal["emerald"] if is_dark else pal["danger"]) if is_fin else pal["text_muted"])
            )
            cap.setBrush(QBrush(QColor(cap_col)))
            cb = cap.boundingRect()
            cap.setPos(cx - cb.width() / 2.0, cy + r + 4.0)
            cap.setZValue(7)
            self.scene.addItem(cap)

    def _draw_transition(self, node: dict[str, Any], *, query: str) -> None:
        pal = get_theme_palette()
        is_dark = pal["name"] == "dark"
        cx, cy = float(node["x"]), float(node["y"])
        w, h = float(node["width"]), float(node["height"])
        rect = QRectF(cx - w / 2.0, cy - h / 2.0, w, h)

        if node["is_silent"]:
            bar_path = QPainterPath()
            bar_path.addRoundedRect(rect, 4.0, 4.0)
            bar = QGraphicsPathItem(bar_path)
            bar.setBrush(QBrush(QColor("#26292D" if is_dark else "#27272A")))
            bar.setPen(QPen(QColor("#525860" if is_dark else "#18181B"), 1.3))
            bar.setZValue(5)
            bar.setToolTip(
                f"Silent / Invisible Transition (τ)\nInternal name: {node['name']}\n"
                f"Incoming arcs: {node['in_degree']}  ·  Outgoing arcs: {node['out_degree']}"
            )
            self.scene.addItem(bar)

            tau_lbl = QGraphicsSimpleTextItem("τ")
            tau_lbl.setFont(QFont("Inter", 8, QFont.Weight.Bold))
            tau_lbl.setBrush(QBrush(QColor("#8E9299" if is_dark else "#D4D4D8")))
            tb = tau_lbl.boundingRect()
            tau_lbl.setPos(cx - tb.width() / 2.0, cy - tb.height() / 2.0)
            tau_lbl.setZValue(6)
            self.scene.addItem(tau_lbl)
            return

        label = str(node["label"] or node["name"])
        matched = bool(query and query in label.lower())

        box_path = QPainterPath()
        box_path.addRoundedRect(rect, 10.0, 10.0)
        box = QGraphicsPathItem(box_path)

        if matched:
            box.setBrush(QBrush(QColor(pal["accent_soft"])))
            box.setPen(QPen(QColor(pal["accent"]), 2.3))
        else:
            box.setBrush(QBrush(QColor(pal["surface"])))
            box.setPen(QPen(QColor(pal["border_strong"]), 1.5))

        box.setZValue(5)
        box.setToolTip(
            f"Transition (Activity): {label}\nInternal name: {node['name']}\n"
            f"Incoming arcs: {node['in_degree']}  ·  Outgoing arcs: {node['out_degree']}"
        )
        self.scene.addItem(box)

        # Signature UI-fluxmine left vertical lime accent bar inside transition card!
        accent_bar = QGraphicsRectItem(
            QRectF(rect.left() + 3.0, rect.top() + 8.0, 3.0, max(12.0, h - 16.0))
        )
        accent_bar.setBrush(QBrush(QColor(pal["accent"])))
        accent_bar.setPen(QPen(Qt.PenStyle.NoPen))
        accent_bar.setZValue(6)
        self.scene.addItem(accent_bar)

        txt = QGraphicsTextItem(label)
        txt.setFont(QFont("Inter", 9, QFont.Weight.DemiBold))
        txt.setDefaultTextColor(QColor(pal["text"]))
        txt.setTextWidth(w - 22.0)
        opt = txt.document().defaultTextOption()
        opt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        txt.document().setDefaultTextOption(opt)
        tb = txt.boundingRect()
        txt.setPos(cx - tb.width() / 2.0 + 3.0, cy - tb.height() / 2.0)
        txt.setZValue(6)
        self.scene.addItem(txt)

    # ------------------------------------------------------------ UI HANDLERS
    def _on_algorithm_changed(self) -> None:
        algo_key = str(self.combo_algo.currentData() or ALGO_INDUCTIVE)
        is_inductive = algo_key == ALGO_INDUCTIVE
        if algo_key == ALGO_HEURISTICS:
            self.lbl_param_alpha.setText("Parameters: PM4Py default")
            self.lbl_param_alpha.setToolTip(
                "dependency_threshold=0.5, and_threshold=0.65, loop_two_threshold=0.5"
            )
        else:
            self.lbl_param_alpha.setText("Parameters: Default (parameter-free)")
            self.lbl_param_alpha.setToolTip("")
        self.lbl_param_alpha.setVisible(not is_inductive)
        self.param_im_box.setVisible(is_inductive)
        if algo_key in self._results_by_algo:
            self._display_algorithm_result(algo_key)

    def _on_noise_slider_changed(self, val: int) -> None:
        self.spin_noise.blockSignals(True)
        self.spin_noise.setValue(val / 100.0)
        self.spin_noise.blockSignals(False)

    def _on_noise_spin_changed(self, val: float) -> None:
        self.slider_noise.blockSignals(True)
        self.slider_noise.setValue(int(round(val * 100)))
        self.slider_noise.blockSignals(False)

    def _on_zoom_slider(self, pct: int) -> None:
        self.lbl_zoom.setText(f"{pct}%")
        self.view.set_zoom_percent(pct)

    def _sync_zoom_slider(self, pct: int) -> None:
        self.slider_zoom.blockSignals(True)
        self.slider_zoom.setValue(pct)
        self.slider_zoom.blockSignals(False)
        self.lbl_zoom.setText(f"{pct}%")

    def _step_zoom(self, delta: int) -> None:
        self.slider_zoom.setValue(max(15, min(300, self.slider_zoom.value() + delta)))

    def _on_orientation_changed(self, orient: str) -> None:
        self._orientation = "TB" if orient == "TB" else "LR"
        if self._active_algo_key in self._results_by_algo:
            self._display_algorithm_result(self._active_algo_key)

    def _on_show_silent_toggled(self, checked: bool) -> None:
        self._show_silent = bool(checked)
        if self._active_layout is not None:
            self._render_petri_net()

    def _on_place_labels_toggled(self, checked: bool) -> None:
        self._show_place_labels = bool(checked)
        if self._active_layout is not None:
            self._render_petri_net()

    def _on_search_changed(self, text: str) -> None:
        self._search_text = text
        if self._active_layout is not None:
            self._render_petri_net()

    def _update_live_badge(self, text: str, state: str | None) -> None:
        dot = {
            "ok": "#C2FF3D",
            "busy": "#FBBF24",
            "err": "#F87171",
            None: "#646970",
        }.get(state, "#646970")
        self.lbl_live_badge.setText(
            f'<span style="color:{dot}; font-size:12px;">●</span>&nbsp;&nbsp;'
            f'<span style="font-size:11px; font-weight:700; letter-spacing:0.4px;">{text}</span>'
        )


__all__ = ["PetriNetPage"]