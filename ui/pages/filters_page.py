"""Universal Disco-style Log Filters workspace matching ``UI-fluxmine``.

Works on ANY event log dataset (Sepsis, BPIC17, CSV, XLSX, XES) and unifies
process-mining filtering rules inside a clean composable filter stack:
- Performance (case duration min/max range with live histogram)
- Endpoints (start / end activity filter)
- Activity Rework (any activity occurring >= N times with optional lifecycle)
- Same-Resource Rework (exact same resource repeating an activity >= N times)
- Follower (Activity A followed by Activity B — directly or eventually)
- Variation (top K% most frequent trace variants)

Applying filters emits the filtered ``DataFrame`` to the entire workspace
(Process Map, Petri Net, Statistics, Cases & Variants) with live case counts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from PySide6.QtCore import QDate, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from analysis.log_filters import (
    TIME_MODE_EVENT_AFTER,
    TIME_MODE_START_IN_RANGE,
    match_event_attribute_positions,
    match_time_cases,
    match_top_k_variant_cases,
)
from core.data_contract import (
    ACTIVITY_ATTRIBUTE,
    CASE_ID_ATTRIBUTE,
    OPTIONAL_ATTRIBUTES,
    TIMESTAMP_ATTRIBUTE,
    parse_event_timestamps,
)
from ui.flux_components import (
    EmptyErrorState,
    FluxToggleSwitch,
    get_theme_palette,
    make_flux_icon,
    make_flux_pixmap,
)
from utils.case_timeline import format_human_duration


FILTER_META: list[tuple[str, str, str, str]] = [
    ("performance", "Performance", "Filter cases by duration range", "animation"),
    ("endpoints", "Endpoints", "Filter cases by start or end activity", "fit"),
    ("rework", "Activity Rework", "Cases repeating a chosen activity ≥ N times", "settings"),
    ("same_resource", "Same-Resource Rework", "Exact same resource repeating an activity", "cases"),
    ("follower", "Follower (A → B)", "Activity A followed later by Activity B", "net"),
    ("variation", "Variation", "Keep top K variants or top K% most frequent variants", "stats"),
    ("time", "Time", "Case start date range / cases with events after a date", "animation"),
    ("event_attribute", "Event Attribute", "Keep events matching values of a selected event attribute", "filter"),
]

TIME_ZONE_CHOICES: list[tuple[str, str]] = [
    ("UTC", "UTC"),
    ("Europe/Amsterdam (zona asli BPIC2012)", "Europe/Amsterdam"),
    ("Asia/Jakarta (WIB)", "Asia/Jakarta"),
]
TIME_MODE_CHOICES: list[tuple[str, str]] = [
    ("Case starts within date range (first event)", TIME_MODE_START_IN_RANGE),
    ("Case has an event after end date", TIME_MODE_EVENT_AFTER),
]


@dataclass
class FilterRule:
    rule_id: int
    kind: str  # performance | endpoints | rework | same_resource | follower | variation | time | event_attribute
    enabled: bool = True
    keep: bool = True  # True = Keep selected, False = Remove selected
    params: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> str:
        p = self.params
        if self.kind == "performance":
            return f"Duration {p.get('min_h', 0):.1f}h – {p.get('max_h', 720):.1f}h"
        if self.kind == "endpoints":
            s = p.get("start_act") or "Any"
            e = p.get("end_act") or "Any"
            return f"Start: {s} · End: {e}"
        if self.kind == "rework":
            act = p.get("activity") or "(select)"
            lc = p.get("lifecycle") or "Any"
            return f"{act} ({lc}) ≥ {p.get('min_count', 2)}×"
        if self.kind == "same_resource":
            act = p.get("activity") or "(select)"
            lc = p.get("lifecycle") or "Any"
            return f"Same resource · {act} ({lc}) ≥ {p.get('min_count', 2)}×"
        if self.kind == "follower":
            a = p.get("from_act") or "(A)"
            b = p.get("to_act") or "(B)"
            rel = "directly →" if p.get("directly") else "eventually →"
            return f"{a} {rel} {b}"
        if self.kind == "variation":
            if p.get("mode") == "top_k":
                return f"Top {int(p.get('top_k', 5))} variants"
            return f"Top {int(p.get('top_pct', 80))}% variants"
        if self.kind == "time":
            tz = p.get("tz", "UTC")
            if p.get("mode") == TIME_MODE_EVENT_AFTER:
                return f"Has event after {p.get('end', '?')} ({tz})"
            return f"First event {p.get('start', '?')} → {p.get('end', '?')} ({tz})"
        if self.kind == "event_attribute":
            attribute = p.get("attribute") or "(select attribute)"
            values = p.get("values") or []
            if len(values) == 1:
                value_text = str(values[0])
            elif values:
                value_text = f"{len(values)} values"
            else:
                value_text = "No values selected"
            return f"{attribute} = {value_text}"
        return self.kind


def evaluate_filter_rules(
    event_df: pd.DataFrame,
    rules: list[FilterRule],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Apply all enabled ``FilterRule`` items sequentially and return filtered df + stats."""
    if event_df is None or event_df.empty:
        return pd.DataFrame(), {"total_cases": 0, "kept_cases": 0, "pct": 0.0, "matched_ids": []}

    c_col = CASE_ID_ATTRIBUTE
    a_col = ACTIVITY_ATTRIBUTE
    t_col = TIMESTAMP_ATTRIBUTE
    r_col = OPTIONAL_ATTRIBUTES[1]  # org:resource
    l_col = OPTIONAL_ATTRIBUTES[0]  # lifecycle:transition

    ts = parse_event_timestamps(event_df[t_col])
    work = pd.DataFrame(
        {
            "_cid": event_df[c_col].astype(str),
            "_act": event_df[a_col].astype(str),
            "_ts": ts,
            "_res": event_df[r_col].fillna("").astype(str).str.strip() if r_col in event_df.columns else "",
            "_lc": event_df[l_col].fillna("").astype(str).str.strip().str.lower() if l_col in event_df.columns else "",
            "_pos": np.arange(len(event_df), dtype=np.int64),
        },
        index=event_df.index,
    )
    work = work.sort_values(["_cid", "_ts", "_pos"], kind="mergesort")

    all_cases = set(work["_cid"].unique())
    total_cases = len(all_cases)
    active_cases = set(all_cases)

    step_counts: list[int] = []  # jumlah case setelah tiap filter aktif
    prev_count = total_cases
    last_step_prev = total_cases
    for rule in rules:
        if not rule.enabled:
            continue
        if rule.kind == "event_attribute":
            attribute = str(rule.params.get("attribute") or "")
            selected_values = [
                str(value)
                for value in (rule.params.get("values") or [])
            ]
            positions = work["_pos"].tolist()
            matches = match_event_attribute_positions(
                event_df,
                positions,
                attribute=attribute,
                selected_values=selected_values,
            )
            if rule.keep:
                row_keep = np.asarray(matches, dtype=bool)
            else:
                row_keep = ~np.asarray(matches, dtype=bool)
            work = work.iloc[np.flatnonzero(row_keep)].copy()
            active_cases = set(work["_cid"].unique())
        elif active_cases:
            sub = work[work["_cid"].isin(active_cases)]
            matched = _match_single_rule(sub, rule)
            if rule.keep:
                active_cases &= matched
            else:
                active_cases -= matched
            work = work[work["_cid"].isin(active_cases)].copy()
        last_step_prev = prev_count
        prev_count = len(active_cases)
        step_counts.append(prev_count)

    positions = sorted(set(int(position) for position in work["_pos"].tolist()))
    filtered_df = event_df.iloc[positions].copy()
    kept_cases = len(active_cases)
    pct = (kept_cases / total_cases * 100.0) if total_cases else 0.0
    return filtered_df, {
        "total_cases": total_cases,
        "kept_cases": kept_cases,
        "pct": pct,
        "matched_ids": sorted(active_cases)[:300],
        "step_counts": step_counts,
        "last_step_prev": int(last_step_prev),
        "last_step_pct": (kept_cases / last_step_prev * 100.0) if last_step_prev else 0.0,
    }


def _match_single_rule(sub: pd.DataFrame, rule: FilterRule) -> set[str]:
    p = rule.params
    if sub.empty:
        return set()

    if rule.kind == "performance":
        min_s = float(p.get("min_h", 0.0)) * 3600.0
        max_s = float(p.get("max_h", 1e9)) * 3600.0
        g = sub.groupby("_cid", sort=False)["_ts"].agg(["min", "max"])
        dur = (g["max"] - g["min"]).dt.total_seconds().fillna(0.0)
        ok = dur[(dur >= min_s) & (dur <= max_s)].index
        return set(ok.astype(str))

    if rule.kind == "endpoints":
        start_req = str(p.get("start_act") or "")
        end_req = str(p.get("end_act") or "")
        g = sub.groupby("_cid", sort=False)["_act"].agg(["first", "last"])
        cond = pd.Series(True, index=g.index)
        if start_req and start_req != "(Any)":
            cond &= g["first"] == start_req
        if end_req and end_req != "(Any)":
            cond &= g["last"] == end_req
        return set(g.index[cond].astype(str))

    if rule.kind == "rework":
        target_act = str(p.get("activity") or "").strip().lower()
        target_lc = str(p.get("lifecycle") or "").strip().lower()
        min_cnt = max(1, int(p.get("min_count", 2)))
        m = sub["_act"].str.strip().str.lower() == target_act
        if target_lc and target_lc != "(any)":
            m &= sub["_lc"] == target_lc
        counts = sub.loc[m].groupby("_cid", sort=False).size()
        return set(counts[counts >= min_cnt].index.astype(str))

    if rule.kind == "same_resource":
        target_act = str(p.get("activity") or "").strip().lower()
        target_lc = str(p.get("lifecycle") or "").strip().lower()
        min_cnt = max(2, int(p.get("min_count", 2)))
        m = (sub["_act"].str.strip().str.lower() == target_act) & (sub["_res"] != "")
        if target_lc and target_lc != "(any)":
            m &= sub["_lc"] == target_lc
        counts = sub.loc[m].groupby(["_cid", "_res"], sort=False).size()
        hit_cids = counts[counts >= min_cnt].index.get_level_values(0).unique()
        return set(hit_cids.astype(str))

    if rule.kind == "follower":
        a_act = str(p.get("from_act") or "").strip().lower()
        b_act = str(p.get("to_act") or "").strip().lower()
        directly = bool(p.get("directly", False))
        if not a_act or not b_act:
            return set(sub["_cid"].unique())

        low_act = sub["_act"].str.strip().str.lower()
        if directly:
            same_c = sub["_cid"] == sub["_cid"].shift(-1)
            strict_t = sub["_ts"] < sub["_ts"].shift(-1)
            hit = (low_act == a_act) & (low_act.shift(-1) == b_act) & same_c & strict_t
            return set(sub.loc[hit, "_cid"].unique())

        # Eventually follows with strictly later timestamp (A before B)
        a_first = sub.loc[low_act == a_act].groupby("_cid", sort=False)["_ts"].min()
        b_last = sub.loc[low_act == b_act].groupby("_cid", sort=False)["_ts"].max()
        common = a_first.index.intersection(b_last.index)
        if common.empty:
            return set()
        valid = a_first.loc[common] < b_last.loc[common]
        return set(common[valid].astype(str))

    if rule.kind == "time":
        try:
            return match_time_cases(
                sub,
                mode=str(p.get("mode") or TIME_MODE_START_IN_RANGE),
                start=str(p.get("start")),
                end=str(p.get("end")),
                tz=str(p.get("tz") or "UTC"),
            )
        except ValueError:
            # Konfigurasi tidak valid (mis. rentang terbalik): filter diabaikan.
            return set(sub["_cid"].unique())

    if rule.kind == "variation" and p.get("mode") == "top_k":
        return match_top_k_variant_cases(sub, int(p.get("top_k", 5)))

    if rule.kind == "variation":
        top_pct = max(5, min(100, int(p.get("top_pct", 80))))
        traces = sub.groupby("_cid", sort=False)["_act"].agg(tuple)
        vc = traces.value_counts()
        cum = vc.cumsum() / max(1, len(traces))
        keep_vars = set(vc[cum <= (top_pct / 100.0)].index)
        if not keep_vars and len(vc):
            keep_vars.add(vc.index[0])
        return set(traces[traces.isin(keep_vars)].index.astype(str))

    return set(sub["_cid"].unique())


class _DurationHistogram(QWidget):
    """Compact FluxMine duration histogram matching ``UI-fluxmine`` FiltersScreen."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(135)
        self._bins: list[int] = []
        self._edges_h: list[float] = []
        self._min_h = 0.0
        self._max_h = 1e9

    def set_data(
        self,
        durations_h: np.ndarray,
        min_h: float,
        max_h: float,
    ) -> None:
        self._min_h = min_h
        self._max_h = max_h
        if durations_h.size == 0:
            self._bins = []
            self._edges_h = []
        else:
            counts, edges = np.histogram(durations_h, bins=24)
            self._bins = [int(x) for x in counts]
            self._edges_h = [float(x) for x in edges]
        self.update()

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme_palette()
        w, h = float(self.width()), float(self.height())
        if not self._bins:
            return

        left, top, right, bottom = 10.0, 12.0, 10.0, 22.0
        cw = max(10.0, w - left - right)
        ch = max(10.0, h - top - bottom)
        max_c = max(self._bins) or 1

        for i in range(4):
            y = top + ch * (i / 3.0)
            p.setPen(QPen(QColor(pal["border"]), 0.8))
            p.drawLine(QPointF(left, y), QPointF(w - right, y))

        n = len(self._bins)
        slot = cw / n
        bw = max(4.0, slot - 4.0)
        for i, cnt in enumerate(self._bins):
            bh = max(2.0, (cnt / max_c) * (ch - 4.0))
            mid_h = (self._edges_h[i] + self._edges_h[i + 1]) / 2.0
            inside = self._min_h <= mid_h <= self._max_h
            col = QColor(pal["accent"]) if inside else QColor(pal["border_strong"])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(
                QRectF(left + i * slot + 2.0, top + ch - bh, bw, bh), 2.5, 2.5
            )

        p.setPen(QColor(pal["text_subtle"]))
        p.setFont(QFont("Segoe UI", 8))
        if self._edges_h:
            for idx, frac in ((0, 0.0), (len(self._edges_h) // 2, 0.5), (-1, 1.0)):
                val_h = self._edges_h[idx]
                lbl = f"{val_h:.0f}h" if val_h < 48 else f"{val_h / 24:.1f}d"
                x = left + frac * (cw - 36.0)
                p.drawText(QRectF(x, top + ch + 4.0, 44.0, 16.0), int(Qt.AlignmentFlag.AlignLeft), lbl)


class FiltersPage(QWidget):
    """Universal Disco-style Process Mining Filter workspace."""

    filter_applied = Signal(object, int, str)  # filtered_df, active_count, summary
    filter_cleared = Signal()
    open_case_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Log Filters")
        self._full_df: pd.DataFrame | None = None
        self._activities: list[str] = []
        self._lifecycles: list[str] = []
        self._event_attributes: list[str] = []
        self._event_attribute_values: dict[str, list[str]] = {}
        self._event_value_widgets: dict[str, QCheckBox] = {}
        self._durations_h: np.ndarray = np.array([], dtype=float)
        self._max_dur_h: float = 100.0
        self._rules: list[FilterRule] = []
        self._data_min_date: str = "2000-01-01"
        self._data_max_date: str = "2000-01-01"
        self._next_id = 1
        self._selected_rule_id: int | None = None
        self._preview_stats: dict[str, Any] = {"total_cases": 0, "kept_cases": 0, "pct": 0.0}

        self._build_ui()
        self.refresh_theme()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # ============================================ LEFT FILTER STACK
        self.stack_panel = QFrame(self)
        self.stack_panel.setObjectName("fluxSidebar")
        self.stack_panel.setFixedWidth(296)
        sp = QVBoxLayout(self.stack_panel)
        sp.setContentsMargins(16, 16, 16, 14)
        sp.setSpacing(10)

        hdr = QHBoxLayout()
        ht = QVBoxLayout()
        ht.setSpacing(1)
        ey = QLabel("LOG TRANSFORMATION")
        ey.setObjectName("sectionLabel")
        self.lbl_stack_title = QLabel("Active Filters  0")
        self.lbl_stack_title.setStyleSheet("font-size: 15px; font-weight: 700;")
        ht.addWidget(ey)
        ht.addWidget(self.lbl_stack_title)
        hdr.addLayout(ht, 1)
        self.lbl_filter_ico = QLabel()
        hdr.addWidget(self.lbl_filter_ico)
        sp.addLayout(hdr)

        self.btn_add_filter = QPushButton("  +  Add Filter…")
        self.btn_add_filter.setObjectName("toolbarBtn")
        self.btn_add_filter.setMinimumHeight(36)
        self.btn_add_filter.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_filter.clicked.connect(self._open_add_filter_menu)
        sp.addWidget(self.btn_add_filter)

        # Scrollable active filter cards
        list_scroll = QScrollArea(self.stack_panel)
        list_scroll.setWidgetResizable(True)
        list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        list_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.rules_container = QWidget()
        self.rules_container.setObjectName("fluxTransparent")
        self.rules_lay = QVBoxLayout(self.rules_container)
        self.rules_lay.setContentsMargins(0, 4, 0, 4)
        self.rules_lay.setSpacing(8)
        self.rules_lay.addStretch(1)
        list_scroll.setWidget(self.rules_container)
        sp.addWidget(list_scroll, 1)

        f_row = QHBoxLayout()
        f_row.setSpacing(8)
        self.btn_reset_stack = QPushButton("Reset All")
        self.btn_reset_stack.setObjectName("toolbarBtn")
        self.btn_reset_stack.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_stack.clicked.connect(self._reset_all_filters)
        f_row.addWidget(self.btn_reset_stack, 1)
        sp.addLayout(f_row)
        body.addWidget(self.stack_panel)

        # ============================================ RIGHT MAIN CONFIG AREA
        right_scroll = QScrollArea(self)
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.Shape.NoFrame)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body.addWidget(right_scroll, 1)

        right = QWidget()
        right.setMinimumWidth(0)
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(20, 18, 20, 18)
        r_lay.setSpacing(14)

        # Empty state if no dataset
        self.empty_state = EmptyErrorState(
            "empty",
            "Load an Event Log to Filter",
            "Import any XES, CSV, Excel, or JSON dataset to apply Performance, Endpoints, Rework, Same-Resource, Follower (A → B), or Variation filters.",
            parent=right,
        )
        r_lay.addWidget(self.empty_state)

        self.main_body = QWidget(right)
        self.main_body.setMinimumWidth(0)
        mb = QVBoxLayout(self.main_body)
        mb.setContentsMargins(0, 0, 0, 0)
        mb.setSpacing(14)

        # 1. Smart Filter Suggestions Card (data-driven for ANY dataset!)
        self.sug_card = QFrame(self.main_body)
        self.sug_card.setObjectName("discoWhitePanel")
        self.sug_card.setMinimumWidth(0)
        from PySide6.QtWidgets import QSizePolicy
        self.sug_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        sc_lay = QVBoxLayout(self.sug_card)
        sc_lay.setContentsMargins(18, 16, 18, 16)
        sc_lay.setSpacing(10)

        s_hdr = QHBoxLayout()
        s_t = QVBoxLayout()
        s_t.setSpacing(1)
        s_ey = QLabel("SMART FILTER SUGGESTIONS")
        s_ey.setObjectName("sectionLabel")
        self.lbl_sug_title = QLabel("Recommended for this Event Log")
        self.lbl_sug_title.setStyleSheet("font-size: 16px; font-weight: 700;")
        s_t.addWidget(s_ey)
        s_t.addWidget(self.lbl_sug_title)
        s_hdr.addLayout(s_t, 1)
        sc_lay.addLayout(s_hdr)

        self.sug_list_lay = QVBoxLayout()
        self.sug_list_lay.setSpacing(8)
        sc_lay.addLayout(self.sug_list_lay)
        mb.addWidget(self.sug_card)

        # 2. Configure Selected Filter Card
        self.cfg_card = QFrame(self.main_body)
        self.cfg_card.setObjectName("discoWhitePanel")
        self.cfg_card.setMinimumWidth(0)
        self.cfg_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        cc = QVBoxLayout(self.cfg_card)
        cc.setContentsMargins(16, 14, 16, 14)
        cc.setSpacing(12)

        c_hdr = QHBoxLayout()
        c_t = QVBoxLayout()
        c_t.setSpacing(1)
        c_ey = QLabel("CONFIGURE SELECTED FILTER")
        c_ey.setObjectName("sectionLabel")
        self.lbl_cfg_title = QLabel("Select or add a filter from the left panel")
        self.lbl_cfg_title.setWordWrap(True)
        self.lbl_cfg_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        c_t.addWidget(c_ey)
        c_t.addWidget(self.lbl_cfg_title)
        c_hdr.addLayout(c_t, 1)

        # Keep selected | Remove selected segmented toggle
        mode_grp = QButtonGroup(self)
        mode_grp.setExclusive(True)
        self.btn_keep = QPushButton("Keep selected")
        self.btn_keep.setObjectName("segLeft")
        self.btn_keep.setCheckable(True)
        self.btn_keep.setChecked(True)
        self.btn_remove = QPushButton("Remove selected")
        self.btn_remove.setObjectName("segRight")
        self.btn_remove.setCheckable(True)
        mode_grp.addButton(self.btn_keep, 0)
        mode_grp.addButton(self.btn_remove, 1)
        self.btn_keep.clicked.connect(lambda: self._set_keep_mode(True))
        self.btn_remove.clicked.connect(lambda: self._set_keep_mode(False))
        c_hdr.addWidget(self.btn_keep)
        c_hdr.addWidget(self.btn_remove)
        cc.addLayout(c_hdr)

        self.cfg_stack = QStackedWidget(self.cfg_card)
        self._build_config_editors()
        cc.addWidget(self.cfg_stack)
        mb.addWidget(self.cfg_card)

        # 3. Matched Cases Live Preview Table
        prev_card = QFrame(self.main_body)
        prev_card.setObjectName("discoWhitePanel")
        prev_card.setMinimumWidth(0)
        prev_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        pc = QVBoxLayout(prev_card)
        pc.setContentsMargins(16, 14, 16, 14)
        pc.setSpacing(8)
        p_hdr = QHBoxLayout()
        self.lbl_matched_hdr = QLabel("MATCHED CASES PREVIEW (DOUBLE-CLICK TO INSPECT)")
        self.lbl_matched_hdr.setObjectName("sectionLabel")
        self.lbl_matched_pct = QLabel("0 / 0 cases")
        self.lbl_matched_pct.setObjectName("pageSubtitle")
        p_hdr.addWidget(self.lbl_matched_hdr, 1)
        p_hdr.addWidget(self.lbl_matched_pct)
        pc.addLayout(p_hdr)

        self.tbl_preview = QTableWidget(0, 3, prev_card)
        self.tbl_preview.setHorizontalHeaderLabels(["Case ID", "Events", "Duration"])
        self.tbl_preview.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_preview.verticalHeader().setVisible(False)
        self.tbl_preview.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_preview.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_preview.setMaximumHeight(190)
        self.tbl_preview.cellDoubleClicked.connect(self._on_preview_case_double_clicked)
        pc.addWidget(self.tbl_preview)
        mb.addWidget(prev_card)

        r_lay.addWidget(self.main_body, 1)
        self.main_body.hide()
        right_scroll.setWidget(right)

        outer.addLayout(body, 1)

        # ============================================ BOTTOM ACTION BAR
        action_bar = QFrame(self)
        action_bar.setObjectName("discoSubBar")
        action_bar.setFixedHeight(58)
        ab = QHBoxLayout(action_bar)
        ab.setContentsMargins(20, 8, 20, 8)
        ab.setSpacing(10)

        self.lbl_bar_status = QLabel("● No filters active")
        self.lbl_bar_status.setObjectName("pageSubtitle")
        ab.addWidget(self.lbl_bar_status, 1)

        self.btn_clear_ws = QPushButton("Clear Workspace Filter")
        self.btn_clear_ws.setObjectName("toolbarBtn")
        self.btn_clear_ws.setMinimumHeight(34)
        self.btn_clear_ws.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_ws.clicked.connect(self._clear_workspace_filter)
        ab.addWidget(self.btn_clear_ws)

        self.btn_apply_filter = QPushButton("Apply Filter  →")
        self.btn_apply_filter.setObjectName("primaryActionBtn")
        self.btn_apply_filter.setMinimumHeight(34)
        self.btn_apply_filter.setMinimumWidth(148)
        self.btn_apply_filter.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_filter.clicked.connect(self._apply_filters_to_workspace)
        ab.addWidget(self.btn_apply_filter)

        outer.addWidget(action_bar)

    def _build_config_editors(self) -> None:
        # 0: Empty placeholder
        w_none = QLabel("Click '+ Add Filter…' on the left or pick a suggested filter above to configure.")
        w_none.setObjectName("pageSubtitle")
        w_none.setWordWrap(True)
        self.cfg_stack.addWidget(w_none)

        # 1: Performance (duration histogram + min/max hours)
        w_perf = QWidget()
        pl = QVBoxLayout(w_perf)
        pl.setContentsMargins(0, 4, 0, 0)
        pl.setSpacing(10)
        self.hist_widget = _DurationHistogram(w_perf)
        pl.addWidget(self.hist_widget)
        row_p = QHBoxLayout()
        row_p.setSpacing(12)
        self.spin_min_h = QDoubleSpinBox()
        self.spin_min_h.setRange(0.0, 100000.0)
        self.spin_min_h.setSuffix(" hrs")
        self.spin_min_h.valueChanged.connect(self._on_editor_changed)
        self.spin_max_h = QDoubleSpinBox()
        self.spin_max_h.setRange(0.0, 100000.0)
        self.spin_max_h.setValue(720.0)
        self.spin_max_h.setSuffix(" hrs")
        self.spin_max_h.valueChanged.connect(self._on_editor_changed)
        row_p.addWidget(QLabel("Min Duration:"))
        row_p.addWidget(self.spin_min_h, 1)
        row_p.addWidget(QLabel("→"))
        row_p.addWidget(QLabel("Max Duration:"))
        row_p.addWidget(self.spin_max_h, 1)
        pl.addLayout(row_p)
        self.cfg_stack.addWidget(w_perf)

        # 2: Endpoints (start & end activity)
        w_end = QWidget()
        el = QHBoxLayout(w_end)
        el.setContentsMargins(0, 4, 0, 0)
        el.setSpacing(14)
        c1 = QVBoxLayout()
        c1.addWidget(QLabel("START ACTIVITY"))
        self.combo_start_act = QComboBox()
        self.combo_start_act.currentIndexChanged.connect(self._on_editor_changed)
        c1.addWidget(self.combo_start_act)
        c2 = QVBoxLayout()
        c2.addWidget(QLabel("END ACTIVITY (OUTCOME)"))
        self.combo_end_act = QComboBox()
        self.combo_end_act.currentIndexChanged.connect(self._on_editor_changed)
        c2.addWidget(self.combo_end_act)
        el.addLayout(c1, 1)
        el.addLayout(c2, 1)
        self.cfg_stack.addWidget(w_end)

        # 3: Rework / Same-Resource Rework (shared editor)
        w_rw = QWidget()
        rl = QHBoxLayout(w_rw)
        rl.setContentsMargins(0, 4, 0, 0)
        rl.setSpacing(12)
        ra = QVBoxLayout()
        ra.addWidget(QLabel("TARGET ACTIVITY"))
        self.combo_rw_act = QComboBox()
        self.combo_rw_act.currentIndexChanged.connect(self._on_editor_changed)
        ra.addWidget(self.combo_rw_act)

        rlc = QVBoxLayout()
        rlc.addWidget(QLabel("LIFECYCLE TRANSITION"))
        self.combo_rw_lc = QComboBox()
        self.combo_rw_lc.currentIndexChanged.connect(self._on_editor_changed)
        rlc.addWidget(self.combo_rw_lc)

        rc = QVBoxLayout()
        rc.addWidget(QLabel("MIN REPETITIONS"))
        self.spin_rw_cnt = QSpinBox()
        self.spin_rw_cnt.setRange(1, 50)
        self.spin_rw_cnt.setValue(2)
        self.spin_rw_cnt.valueChanged.connect(self._on_editor_changed)
        rc.addWidget(self.spin_rw_cnt)

        rl.addLayout(ra, 3)
        rl.addLayout(rlc, 2)
        rl.addLayout(rc, 1)
        self.cfg_stack.addWidget(w_rw)

        # 4: Follower (Activity A -> Activity B)
        w_fol = QWidget()
        fl = QHBoxLayout(w_fol)
        fl.setContentsMargins(0, 4, 0, 0)
        fl.setSpacing(12)
        fa = QVBoxLayout()
        fa.addWidget(QLabel("FIRST ACTIVITY (A)"))
        self.combo_fol_a = QComboBox()
        self.combo_fol_a.currentIndexChanged.connect(self._on_editor_changed)
        fa.addWidget(self.combo_fol_a)

        fb = QVBoxLayout()
        fb.addWidget(QLabel("FOLLOWED BY (B)"))
        self.combo_fol_b = QComboBox()
        self.combo_fol_b.currentIndexChanged.connect(self._on_editor_changed)
        fb.addWidget(self.combo_fol_b)

        fm = QVBoxLayout()
        fm.addWidget(QLabel("SEQUENCE MODE"))
        self.combo_fol_mode = QComboBox()
        self.combo_fol_mode.addItem("Eventually follows (strict timestamp)", False)
        self.combo_fol_mode.addItem("Directly follows (adjacent step)", True)
        self.combo_fol_mode.currentIndexChanged.connect(self._on_editor_changed)
        fm.addWidget(self.combo_fol_mode)

        fl.addLayout(fa, 2)
        fl.addLayout(fb, 2)
        fl.addLayout(fm, 2)
        self.cfg_stack.addWidget(w_fol)

        # 5: Variation (Top K variants atau Top K% of cases)
        w_var = QWidget()
        vl = QHBoxLayout(w_var)
        vl.setContentsMargins(0, 4, 0, 0)
        vl.setSpacing(12)

        vm = QVBoxLayout()
        vm.addWidget(QLabel("VARIANT MODE"))
        self.combo_var_mode = QComboBox()
        self.combo_var_mode.addItem("Top K most frequent variants", "top_k")
        self.combo_var_mode.addItem("Variants covering top % of cases", "pct")
        self.combo_var_mode.currentIndexChanged.connect(self._on_editor_changed)
        vm.addWidget(self.combo_var_mode)

        vv = QVBoxLayout()
        self.lbl_var_value = QLabel("K (NUMBER OF VARIANTS)")
        vv.addWidget(self.lbl_var_value)
        self.spin_var_k = QSpinBox()
        self.spin_var_k.setRange(1, 1000)
        self.spin_var_k.setValue(5)
        self.spin_var_k.valueChanged.connect(self._on_editor_changed)
        vv.addWidget(self.spin_var_k)
        self.spin_var_pct = QSpinBox()
        self.spin_var_pct.setRange(10, 100)
        self.spin_var_pct.setSingleStep(5)
        self.spin_var_pct.setValue(80)
        self.spin_var_pct.setSuffix("% of cases")
        self.spin_var_pct.valueChanged.connect(self._on_editor_changed)
        vv.addWidget(self.spin_var_pct)

        vl.addLayout(vm, 3)
        vl.addLayout(vv, 2)
        vl.addStretch(1)
        self.cfg_stack.addWidget(w_var)

        # 6: Time (rentang tanggal start case / event setelah tanggal tertentu)
        w_time = QWidget()
        tl = QHBoxLayout(w_time)
        tl.setContentsMargins(0, 4, 0, 0)
        tl.setSpacing(12)

        tm = QVBoxLayout()
        tm.addWidget(QLabel("MODE"))
        self.combo_time_mode = QComboBox()
        for label, data in TIME_MODE_CHOICES:
            self.combo_time_mode.addItem(label, data)
        self.combo_time_mode.currentIndexChanged.connect(self._on_editor_changed)
        tm.addWidget(self.combo_time_mode)

        ts_ = QVBoxLayout()
        ts_.addWidget(QLabel("START DATE (inclusive)"))
        self.date_time_start = QDateEdit()
        self.date_time_start.setCalendarPopup(True)
        self.date_time_start.setDisplayFormat("yyyy-MM-dd")
        self.date_time_start.dateChanged.connect(self._on_editor_changed)
        ts_.addWidget(self.date_time_start)

        te = QVBoxLayout()
        te.addWidget(QLabel("END DATE (inclusive)"))
        self.date_time_end = QDateEdit()
        self.date_time_end.setCalendarPopup(True)
        self.date_time_end.setDisplayFormat("yyyy-MM-dd")
        self.date_time_end.dateChanged.connect(self._on_editor_changed)
        te.addWidget(self.date_time_end)

        self.lbl_time_warning = QLabel(
            "Start date tidak boleh setelah end date."
        )
        self.lbl_time_warning.setWordWrap(True)
        self.lbl_time_warning.setStyleSheet(
            "color: #dc2626; font-size: 11px; font-weight: 600;"
        )
        self.lbl_time_warning.hide()
        te.addWidget(self.lbl_time_warning)

        tz_ = QVBoxLayout()
        tz_.addWidget(QLabel("TIME ZONE"))
        self.combo_time_tz = QComboBox()
        for label, data in TIME_ZONE_CHOICES:
            self.combo_time_tz.addItem(label, data)
        self.combo_time_tz.currentIndexChanged.connect(self._on_editor_changed)
        tz_.addWidget(self.combo_time_tz)

        tl.addLayout(tm, 3)
        tl.addLayout(ts_, 2)
        tl.addLayout(te, 2)
        tl.addLayout(tz_, 3)
        self.cfg_stack.addWidget(w_time)

        # 7: Event Attribute (level event, not case-level)
        w_evt = QWidget()
        evt = QVBoxLayout(w_evt)
        evt.setContentsMargins(0, 4, 0, 0)
        evt.setSpacing(8)

        evt_top = QHBoxLayout()
        evt_top.setSpacing(10)

        attr_col = QVBoxLayout()
        attr_col.addWidget(QLabel("EVENT ATTRIBUTE"))
        self.combo_event_attribute = QComboBox()
        self.combo_event_attribute.setMinimumWidth(220)
        self.combo_event_attribute.currentIndexChanged.connect(
            self._on_event_attribute_changed
        )
        attr_col.addWidget(self.combo_event_attribute)
        evt_top.addLayout(attr_col, 2)

        prefix_col = QVBoxLayout()
        prefix_col.addWidget(QLabel("VALUE PREFIX"))
        prefix_row = QHBoxLayout()
        self.txt_event_prefix = QLineEdit()
        self.txt_event_prefix.setPlaceholderText("Example: A_")
        prefix_row.addWidget(self.txt_event_prefix, 1)
        self.btn_event_select_prefix = QPushButton("Select Prefix")
        self.btn_event_select_prefix.setObjectName("toolbarBtn")
        self.btn_event_select_prefix.clicked.connect(
            self._select_event_values_by_prefix
        )
        prefix_row.addWidget(self.btn_event_select_prefix)
        prefix_col.addLayout(prefix_row)
        evt_top.addLayout(prefix_col, 2)
        evt.addLayout(evt_top)

        value_tools = QHBoxLayout()
        value_tools.setSpacing(8)
        self.txt_event_value_search = QLineEdit()
        self.txt_event_value_search.setPlaceholderText("Search values...")
        self.txt_event_value_search.textChanged.connect(
            self._refresh_event_value_visibility
        )
        value_tools.addWidget(self.txt_event_value_search, 1)

        self.btn_event_select_all = QPushButton("Select All")
        self.btn_event_select_all.setObjectName("toolbarBtn")
        self.btn_event_select_all.clicked.connect(
            self._select_all_visible_event_values
        )
        value_tools.addWidget(self.btn_event_select_all)

        self.btn_event_clear = QPushButton("Clear Selection")
        self.btn_event_clear.setObjectName("toolbarBtn")
        self.btn_event_clear.clicked.connect(
            self._clear_event_value_selection
        )
        value_tools.addWidget(self.btn_event_clear)
        evt.addLayout(value_tools)

        self.lbl_event_value_count = QLabel("0 of 0 values selected")
        self.lbl_event_value_count.setObjectName("pageSubtitle")
        evt.addWidget(self.lbl_event_value_count)

        self.event_values_scroll = QScrollArea(w_evt)
        self.event_values_scroll.setWidgetResizable(True)
        self.event_values_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.event_values_scroll.setMaximumHeight(190)
        self.event_values_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.event_values_container = QWidget()
        self.event_values_container.setObjectName("fluxTransparent")
        self.event_values_layout = QVBoxLayout(self.event_values_container)
        self.event_values_layout.setContentsMargins(2, 2, 2, 2)
        self.event_values_layout.setSpacing(4)
        self.event_values_layout.addStretch(1)
        self.event_values_scroll.setWidget(self.event_values_container)
        evt.addWidget(self.event_values_scroll)

        self.cfg_stack.addWidget(w_evt)

    # ------------------------------------------------------------------ API
    def set_event_data(self, event_df: pd.DataFrame | None) -> None:
        self._full_df = event_df
        self._rules = []
        self._selected_rule_id = None

        if event_df is None or event_df.empty:
            self._activities = []
            self._lifecycles = []
            self._event_attributes = []
            self._event_attribute_values = {}
            self._durations_h = np.array([], dtype=float)
            self.empty_state.show()
            self.main_body.hide()
            self._rebuild_rule_cards()
            self.lbl_bar_status.setText("● No dataset loaded")
            return

        self.empty_state.hide()
        self.main_body.show()

        self._activities = sorted(
            event_df[ACTIVITY_ATTRIBUTE].dropna().astype(str).unique().tolist()
        )
        lc_col = OPTIONAL_ATTRIBUTES[0]
        if lc_col in event_df.columns:
            self._lifecycles = ["(Any)"] + sorted(
                event_df[lc_col].dropna().astype(str).unique().tolist()
            )
        else:
            self._lifecycles = ["(Any)"]

        excluded_event_columns = {
            CASE_ID_ATTRIBUTE,
            ACTIVITY_ATTRIBUTE,
            TIMESTAMP_ATTRIBUTE,
        }
        self._event_attributes = []
        self._event_attribute_values = {}
        for column in event_df.columns:
            name = str(column)
            if name in excluded_event_columns:
                continue
            if name.startswith("case:"):
                continue
            if name.startswith("time:"):
                continue
            values = sorted(
                {
                    str(value).strip()
                    for value in event_df[name].dropna().tolist()
                    if str(value).strip()
                },
                key=lambda value: value.lower(),
            )
            if event_df[name].isna().any() or any(
                str(value).strip() == ""
                for value in event_df[name].tolist()
            ):
                values.append("(empty)")
            if values:
                self._event_attributes.append(name)
                self._event_attribute_values[name] = values

        # Activity and lifecycle remain directly usable as event attributes.
        if ACTIVITY_ATTRIBUTE in event_df.columns:
            activity_values = sorted(
                {
                    str(value).strip()
                    for value in event_df[ACTIVITY_ATTRIBUTE].dropna().tolist()
                    if str(value).strip()
                },
                key=lambda value: value.lower(),
            )
            if event_df[ACTIVITY_ATTRIBUTE].isna().any() or any(
                str(value).strip() == ""
                for value in event_df[ACTIVITY_ATTRIBUTE].tolist()
            ):
                activity_values.append("(empty)")
            self._event_attributes.insert(0, ACTIVITY_ATTRIBUTE)
            self._event_attribute_values[ACTIVITY_ATTRIBUTE] = activity_values

        # Precompute case durations for histogram
        ts = parse_event_timestamps(event_df[TIMESTAMP_ATTRIBUTE])
        tmp = pd.DataFrame({"c": event_df[CASE_ID_ATTRIBUTE].astype(str), "t": ts})
        g = tmp.groupby("c", sort=False)["t"].agg(["min", "max"])
        durs_h = ((g["max"] - g["min"]).dt.total_seconds().dropna() / 3600.0).to_numpy(dtype=float)
        self._durations_h = np.clip(durs_h, 0.0, None)
        self._max_dur_h = float(np.max(self._durations_h)) if self._durations_h.size else 24.0
        self._max_dur_h = max(1.0, round(self._max_dur_h, 1))

        valid_ts = ts.dropna()
        if valid_ts.empty:
            self._data_min_date = self._data_max_date = "2000-01-01"
        else:
            self._data_min_date = valid_ts.min().strftime("%Y-%m-%d")
            self._data_max_date = valid_ts.max().strftime("%Y-%m-%d")

        self._populate_combos()
        self._build_smart_suggestions()
        self._rebuild_rule_cards()
        self._recompute_preview()

    def active_filter_count(self) -> int:
        return sum(1 for r in self._rules if r.enabled)

    def refresh_theme(self) -> None:
        pal = get_theme_palette()
        self.lbl_filter_ico.setPixmap(make_flux_pixmap("filter", pal["text_muted"], 16))
        self.lbl_stack_title.setStyleSheet(
            f"font-size: 15px; font-weight: 700; color: {pal['text']};"
        )
        self.lbl_sug_title.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {pal['text']};"
        )
        self.lbl_cfg_title.setStyleSheet(
            f"font-size: 15px; font-weight: 700; color: {pal['text']};"
        )
        self.empty_state.apply_theme()
        self.hist_widget.update()
        self._rebuild_rule_cards()

    # ------------------------------------------------------------------ internals
    def _populate_combos(self) -> None:
        for cb, with_any in (
            (self.combo_start_act, True),
            (self.combo_end_act, True),
            (self.combo_rw_act, False),
            (self.combo_fol_a, False),
            (self.combo_fol_b, False),
        ):
            cb.blockSignals(True)
            cb.clear()
            if with_any:
                cb.addItem("(Any)")
            cb.addItems(self._activities)
            cb.blockSignals(False)

        self.combo_event_attribute.blockSignals(True)
        self.combo_event_attribute.clear()
        self.combo_event_attribute.addItems(self._event_attributes)
        self.combo_event_attribute.blockSignals(False)

        self.combo_rw_lc.blockSignals(True)
        self.combo_rw_lc.clear()
        self.combo_rw_lc.addItems(self._lifecycles)
        self.combo_rw_lc.blockSignals(False)

    def _build_smart_suggestions(self) -> None:
        while self.sug_list_lay.count():
            it = self.sug_list_lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()

        suggestions: list[tuple[str, str, str, dict[str, Any]]] = [
            (
                "variation",
                "Variation Filter",
                "Focus on the top 80% most frequent process variants to simplify complex spaghetti models.",
                {"top_pct": 80},
            ),
        ]

        a_values = self._event_attribute_values.get(ACTIVITY_ATTRIBUTE, [])
        a_prefix_values = [value for value in a_values if value.startswith("A_")]
        if a_prefix_values:
            suggestions.append(
                (
                    "event_attribute",
                    "A1: Activities starting with A_",
                    "Keep only event records whose activity name starts with A_.",
                    {
                        "attribute": ACTIVITY_ATTRIBUTE,
                        "values": a_prefix_values,
                        "prefix": "A_",
                    },
                )
            )

        lc_values = self._event_attribute_values.get(OPTIONAL_ATTRIBUTES[0], [])
        complete_values = [
            value
            for value in lc_values
            if str(value).strip().lower() == "complete"
        ]
        if complete_values:
            suggestions.append(
                (
                    "event_attribute",
                    "A2: Lifecycle COMPLETE",
                    "Keep only event records with lifecycle transition COMPLETE.",
                    {
                        "attribute": OPTIONAL_ATTRIBUTES[0],
                        "values": complete_values,
                        "prefix": "",
                    },
                )
            )

        # Data-driven suggestions (adapts automatically to BPIC17, Sepsis, or any log!)
        act_lower = {a.lower(): a for a in self._activities}
        if "o_cancelled" in act_lower and "o_accepted" in act_lower:
            suggestions.append(
                (
                    "follower",
                    "Follower: Cancelled → Accepted",
                    "Find cases where an offer cancellation is followed later by offer acceptance.",
                    {
                        "from_act": act_lower["o_cancelled"],
                        "to_act": act_lower["o_accepted"],
                        "directly": False,
                    },
                )
            )
        if "w_assess potential fraud" in act_lower:
            suggestions.append(
                (
                    "same_resource",
                    "Same-Resource Rework: Fraud Assessment",
                    "Detect cases where the exact same resource completed fraud assessment ≥ 2 times.",
                    {
                        "activity": act_lower["w_assess potential fraud"],
                        "lifecycle": "complete" if any(l.lower() == "complete" for l in self._lifecycles) else "(Any)",
                        "min_count": 2,
                    },
                )
            )
        elif len(self._activities) >= 2:
            suggestions.append(
                (
                    "follower",
                    f"Follower: {self._activities[0]} → {self._activities[-1]}",
                    "Filter cases following a specific activity transition sequence in strict timestamp order.",
                    {
                        "from_act": self._activities[0],
                        "to_act": self._activities[-1],
                        "directly": False,
                    },
                )
            )

        pal = get_theme_palette()
        for kind, title, desc, params in suggestions:
            row = QFrame(self.sug_card)
            row.setStyleSheet(
                f"QFrame {{ background: {pal['inset']}; border: 1px solid {pal['border']}; border-radius: 10px; }}"
            )
            rl = QHBoxLayout(row)
            rl.setContentsMargins(14, 10, 14, 10)
            rl.setSpacing(12)

            ico = QLabel()
            ico.setFixedSize(34, 34)
            ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ico.setStyleSheet(
                f"background: {pal['accent_soft']}; border-radius: 8px;"
            )
            ico.setPixmap(make_flux_pixmap("stats", pal["accent"], 16))
            rl.addWidget(ico)

            txt = QVBoxLayout()
            txt.setSpacing(2)
            lt = QLabel(title)
            lt.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {pal['text']}; border: none; background: transparent;")
            ld = QLabel(desc)
            ld.setWordWrap(True)
            ld.setStyleSheet(f"font-size: 11px; color: {pal['text_muted']}; border: none; background: transparent;")
            txt.addWidget(lt)
            txt.addWidget(ld)
            rl.addLayout(txt, 1)

            btn = QPushButton("Add filter")
            btn.setObjectName("toolbarBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(
                lambda _c=False, k=kind, pr=dict(params): self._add_rule(k, pr)
            )
            rl.addWidget(btn)
            self.sug_list_lay.addWidget(row)

    def _open_add_filter_menu(self) -> None:
        menu = QMenu(self)
        pal = get_theme_palette()
        for kind, title, desc, ico_name in FILTER_META:
            act = menu.addAction(
                make_flux_icon(ico_name, pal["accent"], size=15),
                f"{title}  —  {desc}",
            )
            act.triggered.connect(lambda _c=False, k=kind: self._add_rule(k))
        menu.exec(self.btn_add_filter.mapToGlobal(self.btn_add_filter.rect().bottomLeft()))

    def _default_params_for(self, kind: str) -> dict[str, Any]:
        first_act = self._activities[0] if self._activities else ""
        second_act = self._activities[1] if len(self._activities) > 1 else first_act
        if kind == "performance":
            return {"min_h": 0.0, "max_h": self._max_dur_h}
        if kind == "endpoints":
            return {"start_act": "(Any)", "end_act": "(Any)"}
        if kind in ("rework", "same_resource"):
            return {"activity": first_act, "lifecycle": "(Any)", "min_count": 2}
        if kind == "follower":
            return {"from_act": first_act, "to_act": second_act, "directly": False}
        if kind == "time":
            return {
                "mode": TIME_MODE_START_IN_RANGE,
                "start": getattr(self, "_data_min_date", "2000-01-01"),
                "end": getattr(self, "_data_max_date", "2000-01-01"),
                "tz": "UTC",
            }
        if kind == "event_attribute":
            attribute = (
                ACTIVITY_ATTRIBUTE
                if ACTIVITY_ATTRIBUTE in self._event_attributes
                else (self._event_attributes[0] if self._event_attributes else "")
            )
            values = list(self._event_attribute_values.get(attribute, []))
            return {
                "attribute": attribute,
                "values": values,
                "prefix": "A_" if attribute == ACTIVITY_ATTRIBUTE else "",
            }
        return {"mode": "pct", "top_pct": 80}

    def _add_rule(self, kind: str, custom_params: dict[str, Any] | None = None) -> None:
        params = dict(custom_params) if custom_params is not None else self._default_params_for(kind)
        rule = FilterRule(rule_id=self._next_id, kind=kind, enabled=True, keep=True, params=params)
        self._next_id += 1
        self._rules.append(rule)
        self._selected_rule_id = rule.rule_id
        self._rebuild_rule_cards()
        self._load_rule_into_editor(rule)
        self._recompute_preview()

    def _rebuild_rule_cards(self) -> None:
        while self.rules_lay.count() > 1:
            it = self.rules_lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()

        self.lbl_stack_title.setText(f"Active Filters  ({len(self._rules)})")
        pal = get_theme_palette()

        for idx, rule in enumerate(self._rules):
            is_sel = rule.rule_id == self._selected_rule_id
            card = QFrame(self.rules_container)
            border = pal["accent"] if is_sel else pal["border"]
            bg = pal["surface_hi"] if is_sel else pal["surface"]
            card.setStyleSheet(
                f"QFrame {{ background: {bg}; border: 1px solid {border}; border-radius: 10px; }}"
            )
            card.setCursor(Qt.CursorShape.PointingHandCursor)

            cl = QHBoxLayout(card)
            cl.setContentsMargins(10, 9, 10, 9)
            cl.setSpacing(8)

            num = QLabel(f"{idx + 1:02d}")
            num.setFixedSize(24, 24)
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setStyleSheet(
                f"background: {pal['inset']}; color: {pal['accent'] if is_sel else pal['text_muted']}; "
                "border: none; border-radius: 6px; font-family: Consolas, monospace; font-size: 10px; font-weight: 700;"
            )
            cl.addWidget(num)

            info = QVBoxLayout()
            info.setSpacing(1)
            k_lbl = QLabel(rule.kind.replace("_", " ").upper())
            k_lbl.setStyleSheet(f"font-size: 9px; font-weight: 700; color: {pal['text_subtle']}; border: none; background: transparent;")
            s_lbl = QLabel(rule.summary())
            s_lbl.setWordWrap(True)
            s_lbl.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {pal['text']}; border: none; background: transparent;")
            info.addWidget(k_lbl)
            info.addWidget(s_lbl)
            cl.addLayout(info, 1)

            sw = FluxToggleSwitch(checked=rule.enabled, parent=card)
            sw.toggled.connect(lambda c, rid=rule.rule_id: self._toggle_rule(rid, c))
            cl.addWidget(sw)

            btn_del = QPushButton("×")
            btn_del.setFixedSize(22, 22)
            btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_del.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; color: {pal['text_muted']}; font-size: 14px; font-weight: 700; }}"
                f"QPushButton:hover {{ color: {pal['danger']}; }}"
            )
            btn_del.clicked.connect(lambda _c=False, rid=rule.rule_id: self._delete_rule(rid))
            cl.addWidget(btn_del)

            card.mousePressEvent = lambda _e, r=rule: self._select_rule(r)  # type: ignore[method-assign]
            self.rules_lay.insertWidget(idx, card)

    def _select_rule(self, rule: FilterRule) -> None:
        self._selected_rule_id = rule.rule_id
        self._rebuild_rule_cards()
        self._load_rule_into_editor(rule)

    def _toggle_rule(self, rule_id: int, enabled: bool) -> None:
        for r in self._rules:
            if r.rule_id == rule_id:
                r.enabled = enabled
                break
        self._recompute_preview()

    def _delete_rule(self, rule_id: int) -> None:
        self._rules = [r for r in self._rules if r.rule_id != rule_id]
        if self._selected_rule_id == rule_id:
            self._selected_rule_id = self._rules[0].rule_id if self._rules else None
        self._rebuild_rule_cards()
        cur = self._current_rule()
        if cur is not None:
            self._load_rule_into_editor(cur)
        else:
            self.cfg_stack.setCurrentIndex(0)
            self.lbl_cfg_title.setText("Select or add a filter from the left panel")
        self._recompute_preview()

    def _current_rule(self) -> FilterRule | None:
        for r in self._rules:
            if r.rule_id == self._selected_rule_id:
                return r
        return None

    def _load_rule_into_editor(self, rule: FilterRule) -> None:
        self.lbl_time_warning.hide()
        title_map = {k: t for k, t, _, _ in FILTER_META}
        self.lbl_cfg_title.setText(f"{title_map.get(rule.kind, rule.kind)}  ·  {rule.summary()}")
        self.btn_keep.setChecked(rule.keep)
        self.btn_remove.setChecked(not rule.keep)

        p = rule.params
        if rule.kind == "performance":
            self.cfg_stack.setCurrentIndex(1)
            self.spin_min_h.blockSignals(True)
            self.spin_max_h.blockSignals(True)
            self.spin_min_h.setValue(float(p.get("min_h", 0.0)))
            self.spin_max_h.setValue(float(p.get("max_h", self._max_dur_h)))
            self.spin_min_h.blockSignals(False)
            self.spin_max_h.blockSignals(False)
            self.hist_widget.set_data(
                self._durations_h,
                float(p.get("min_h", 0.0)),
                float(p.get("max_h", self._max_dur_h)),
            )
        elif rule.kind == "endpoints":
            self.cfg_stack.setCurrentIndex(2)
            self._set_combo_text(self.combo_start_act, str(p.get("start_act") or "(Any)"))
            self._set_combo_text(self.combo_end_act, str(p.get("end_act") or "(Any)"))
        elif rule.kind in ("rework", "same_resource"):
            self.cfg_stack.setCurrentIndex(3)
            self._set_combo_text(self.combo_rw_act, str(p.get("activity") or ""))
            self._set_combo_text(self.combo_rw_lc, str(p.get("lifecycle") or "(Any)"))
            self.spin_rw_cnt.blockSignals(True)
            self.spin_rw_cnt.setValue(int(p.get("min_count", 2)))
            self.spin_rw_cnt.blockSignals(False)
        elif rule.kind == "follower":
            self.cfg_stack.setCurrentIndex(4)
            self._set_combo_text(self.combo_fol_a, str(p.get("from_act") or ""))
            self._set_combo_text(self.combo_fol_b, str(p.get("to_act") or ""))
            self.combo_fol_mode.blockSignals(True)
            self.combo_fol_mode.setCurrentIndex(1 if p.get("directly") else 0)
            self.combo_fol_mode.blockSignals(False)
        elif rule.kind == "variation":
            self.cfg_stack.setCurrentIndex(5)
            for w in (self.combo_var_mode, self.spin_var_k, self.spin_var_pct):
                w.blockSignals(True)
            self.combo_var_mode.setCurrentIndex(0 if p.get("mode") == "top_k" else 1)
            self.spin_var_k.setValue(int(p.get("top_k", 5)))
            self.spin_var_pct.setValue(int(p.get("top_pct", 80)))
            for w in (self.combo_var_mode, self.spin_var_k, self.spin_var_pct):
                w.blockSignals(False)
            self._sync_variation_widgets()
        elif rule.kind == "time":
            self.cfg_stack.setCurrentIndex(6)
            widgets = (
                self.combo_time_mode,
                self.date_time_start,
                self.date_time_end,
                self.combo_time_tz,
            )
            for w in widgets:
                w.blockSignals(True)
            idx = self.combo_time_mode.findData(p.get("mode", TIME_MODE_START_IN_RANGE))
            self.combo_time_mode.setCurrentIndex(max(0, idx))
            self.date_time_start.setDate(
                QDate.fromString(str(p.get("start", self._data_min_date)), "yyyy-MM-dd")
            )
            self.date_time_end.setDate(
                QDate.fromString(str(p.get("end", self._data_max_date)), "yyyy-MM-dd")
            )
            idx = self.combo_time_tz.findData(p.get("tz", "UTC"))
            self.combo_time_tz.setCurrentIndex(max(0, idx))
            for w in widgets:
                w.blockSignals(False)

            loaded_mode = str(p.get("mode", TIME_MODE_START_IN_RANGE))
            loaded_start = self.date_time_start.date()
            loaded_end = self.date_time_end.date()
            self.lbl_time_warning.setVisible(
                loaded_mode == TIME_MODE_START_IN_RANGE
                and loaded_start.isValid()
                and loaded_end.isValid()
                and loaded_start > loaded_end
            )
        elif rule.kind == "event_attribute":
            self.cfg_stack.setCurrentIndex(7)
            attribute = str(p.get("attribute") or "")
            self.combo_event_attribute.blockSignals(True)
            idx = self.combo_event_attribute.findText(
                attribute,
                Qt.MatchFlag.MatchFixedString,
            )
            if idx >= 0:
                self.combo_event_attribute.setCurrentIndex(idx)
            elif self.combo_event_attribute.count():
                self.combo_event_attribute.setCurrentIndex(0)
                attribute = self.combo_event_attribute.currentText()
                rule.params["attribute"] = attribute
            self.combo_event_attribute.blockSignals(False)
            self.txt_event_prefix.blockSignals(True)
            self.txt_event_prefix.setText(str(p.get("prefix") or ""))
            self.txt_event_prefix.blockSignals(False)
            self.txt_event_value_search.blockSignals(True)
            self.txt_event_value_search.clear()
            self.txt_event_value_search.blockSignals(False)
            self._populate_event_attribute_values(
                attribute,
                list(p.get("values") or []),
            )

    def _on_event_attribute_changed(self, _index: int = -1) -> None:
        rule = self._current_rule()
        if rule is None or rule.kind != "event_attribute":
            return
        attribute = self.combo_event_attribute.currentText()
        if not attribute:
            return
        rule.params["attribute"] = attribute
        rule.params["values"] = []
        rule.params["prefix"] = (
            "A_" if attribute == ACTIVITY_ATTRIBUTE else ""
        )
        self.txt_event_prefix.blockSignals(True)
        self.txt_event_prefix.setText(str(rule.params["prefix"]))
        self.txt_event_prefix.blockSignals(False)
        self._populate_event_attribute_values(attribute, [])
        self._on_editor_changed()

    def _populate_event_attribute_values(
        self,
        attribute: str,
        selected_values: list[str],
    ) -> None:
        while self.event_values_layout.count() > 1:
            item = self.event_values_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._event_value_widgets = {}

        values = self._event_attribute_values.get(attribute, [])
        selected = set(str(value) for value in selected_values)
        for value in values:
            checkbox = QCheckBox(value)
            checkbox.setChecked(value in selected)
            checkbox.toggled.connect(
                lambda _checked=False, v=value: self._on_event_value_toggled(v)
            )
            self.event_values_layout.insertWidget(
                self.event_values_layout.count() - 1,
                checkbox,
            )
            self._event_value_widgets[value] = checkbox

        self._refresh_event_value_visibility()
        self._update_event_value_count()

    def _on_event_value_toggled(self, _value: str) -> None:
        rule = self._current_rule()
        if rule is None or rule.kind != "event_attribute":
            return
        rule.params["values"] = [
            value
            for value, checkbox in self._event_value_widgets.items()
            if checkbox.isChecked()
        ]
        self._update_event_value_count()
        self._on_editor_changed()

    def _refresh_event_value_visibility(self, *_args: Any) -> None:
        query = self.txt_event_value_search.text().strip().lower()
        for value, checkbox in self._event_value_widgets.items():
            checkbox.setVisible(not query or query in value.lower())

    def _select_all_visible_event_values(self) -> None:
        for checkbox in self._event_value_widgets.values():
            if checkbox.isVisible():
                checkbox.setChecked(True)

    def _clear_event_value_selection(self) -> None:
        for checkbox in self._event_value_widgets.values():
            checkbox.setChecked(False)

    def _select_event_values_by_prefix(self) -> None:
        prefix = self.txt_event_prefix.text().strip()
        if not prefix:
            return
        for value, checkbox in self._event_value_widgets.items():
            if value.startswith(prefix):
                checkbox.setChecked(True)
        rule = self._current_rule()
        if rule is not None and rule.kind == "event_attribute":
            rule.params["prefix"] = prefix
            self._on_editor_changed()

    def _update_event_value_count(self) -> None:
        total = len(self._event_value_widgets)
        selected = sum(
            1
            for checkbox in self._event_value_widgets.values()
            if checkbox.isChecked()
        )
        self.lbl_event_value_count.setText(
            f"{selected} of {total} values selected"
        )

    def _sync_variation_widgets(self) -> None:
        top_k = self.combo_var_mode.currentData() == "top_k"
        self.spin_var_k.setVisible(top_k)
        self.spin_var_pct.setVisible(not top_k)
        self.lbl_var_value.setText(
            "K (NUMBER OF VARIANTS)" if top_k else "COVERAGE (% OF CASES)"
        )

    @staticmethod
    def _set_combo_text(cb: QComboBox, text: str) -> None:
        cb.blockSignals(True)
        idx = cb.findText(text, Qt.MatchFlag.MatchFixedString)
        if idx >= 0:
            cb.setCurrentIndex(idx)
        cb.blockSignals(False)

    def _set_keep_mode(self, keep: bool) -> None:
        rule = self._current_rule()
        if rule is None:
            return
        rule.keep = keep
        self._recompute_preview()

    def _on_editor_changed(self, *_args: Any) -> None:
        rule = self._current_rule()
        if rule is None:
            return

        time_range_invalid = False

        if rule.kind == "performance":
            rule.params["min_h"] = float(self.spin_min_h.value())
            rule.params["max_h"] = float(self.spin_max_h.value())
            self.hist_widget.set_data(
                self._durations_h, rule.params["min_h"], rule.params["max_h"]
            )
        elif rule.kind == "endpoints":
            rule.params["start_act"] = self.combo_start_act.currentText()
            rule.params["end_act"] = self.combo_end_act.currentText()
        elif rule.kind in ("rework", "same_resource"):
            rule.params["activity"] = self.combo_rw_act.currentText()
            rule.params["lifecycle"] = self.combo_rw_lc.currentText()
            rule.params["min_count"] = int(self.spin_rw_cnt.value())
        elif rule.kind == "follower":
            rule.params["from_act"] = self.combo_fol_a.currentText()
            rule.params["to_act"] = self.combo_fol_b.currentText()
            rule.params["directly"] = bool(self.combo_fol_mode.currentData())
        elif rule.kind == "variation":
            rule.params["mode"] = str(self.combo_var_mode.currentData() or "pct")
            rule.params["top_k"] = int(self.spin_var_k.value())
            rule.params["top_pct"] = int(self.spin_var_pct.value())
            self._sync_variation_widgets()
        elif rule.kind == "time":
            mode = str(self.combo_time_mode.currentData() or TIME_MODE_START_IN_RANGE)
            start_date = self.date_time_start.date()
            end_date = self.date_time_end.date()

            # Mode event-after hanya memakai end date, jadi start date tidak
            # perlu divalidasi pada mode tersebut.
            time_range_invalid = (
                mode == TIME_MODE_START_IN_RANGE
                and start_date.isValid()
                and end_date.isValid()
                and start_date > end_date
            )

            rule.params["mode"] = mode
            rule.params["start"] = start_date.toString("yyyy-MM-dd")
            rule.params["end"] = end_date.toString("yyyy-MM-dd")
            rule.params["tz"] = str(self.combo_time_tz.currentData() or "UTC")

            self.lbl_time_warning.setVisible(time_range_invalid)
        elif rule.kind == "event_attribute":
            rule.params["attribute"] = self.combo_event_attribute.currentText()
            rule.params["prefix"] = self.txt_event_prefix.text().strip()
            rule.params["values"] = [
                value
                for value, checkbox in self._event_value_widgets.items()
                if checkbox.isChecked()
            ]

        title_map = {k: t for k, t, _, _ in FILTER_META}
        self.lbl_cfg_title.setText(
            f"{title_map.get(rule.kind, rule.kind)}  ·  {rule.summary()}"
        )
        self._rebuild_rule_cards()

        if time_range_invalid:
            self.lbl_bar_status.setText(
                "● Rentang tanggal tidak valid — perbaiki Start Date atau End Date."
            )
            self.lbl_matched_pct.setText("Preview belum diperbarui karena rentang tanggal tidak valid.")
            self.tbl_preview.setRowCount(0)
            return

        self._recompute_preview()

    def _recompute_preview(self) -> None:
        if self._full_df is None or self._full_df.empty:
            return

        for rule in self._rules:
            if not rule.enabled or rule.kind != "time":
                continue
            if rule.params.get("mode") != TIME_MODE_START_IN_RANGE:
                continue
            start_date = QDate.fromString(str(rule.params.get("start", "")), "yyyy-MM-dd")
            end_date = QDate.fromString(str(rule.params.get("end", "")), "yyyy-MM-dd")
            if start_date.isValid() and end_date.isValid() and start_date > end_date:
                self.lbl_bar_status.setText(
                    "● Rentang tanggal tidak valid — perbaiki Start Date atau End Date."
                )
                self.lbl_matched_pct.setText(
                    "Preview belum diperbarui karena rentang tanggal tidak valid."
                )
                self.tbl_preview.setRowCount(0)
                return
        filtered_df, stats = evaluate_filter_rules(self._full_df, self._rules)
        self._preview_stats = stats
        cnt = self.active_filter_count()
        self.lbl_matched_pct.setText(
            f"Keeping {stats['kept_cases']:,} / {stats['total_cases']:,} cases ({stats['pct']:.1f}%)"
            + (
                f"  ·  last filter: {stats['last_step_pct']:.2f}% of previous step"
                if cnt >= 2
                else ""
            )
        )
        step_txt = ""
        if cnt >= 2:
            step_txt = (
                f"  ·  Last filter keeps {stats['kept_cases']:,} of "
                f"{stats['last_step_prev']:,} cases from previous step "
                f"({stats['last_step_pct']:.2f}%)"
            )
        self.lbl_bar_status.setText(
            f"● Preview updated with {cnt} active filter(s)  ·  "
            f"Keeping {stats['kept_cases']:,} / {stats['total_cases']:,} cases "
            f"({stats['pct']:.1f}%)" + step_txt
        )
        self.lbl_matched_pct.setToolTip(step_txt.strip(" ·"))

        # Populate compact preview table (up to 60 matched cases)
        self.tbl_preview.setRowCount(0)
        if filtered_df.empty:
            return
        ts = parse_event_timestamps(filtered_df[TIMESTAMP_ATTRIBUTE])
        tmp = pd.DataFrame(
            {"c": filtered_df[CASE_ID_ATTRIBUTE].astype(str), "t": ts}
        )
        g = tmp.groupby("c", sort=True).agg(cnt=("t", "size"), s=("t", "min"), e=("t", "max")).head(60)
        self.tbl_preview.setRowCount(len(g))
        for i, (cid, row) in enumerate(g.iterrows()):
            dur_s = (row["e"] - row["s"]).total_seconds() if pd.notna(row["s"]) and pd.notna(row["e"]) else 0.0
            self.tbl_preview.setItem(i, 0, QTableWidgetItem(str(cid)))
            self.tbl_preview.setItem(i, 1, QTableWidgetItem(f"{int(row['cnt']):,}"))
            self.tbl_preview.setItem(i, 2, QTableWidgetItem(format_human_duration(dur_s)))

    def _on_preview_case_double_clicked(self, row: int, _col: int) -> None:
        item = self.tbl_preview.item(row, 0)
        if item is not None and item.text():
            self.open_case_requested.emit(item.text())

    def _reset_all_filters(self) -> None:
        self._rules = []
        self._selected_rule_id = None
        self.cfg_stack.setCurrentIndex(0)
        self.lbl_cfg_title.setText("Select or add a filter from the left panel")
        self._rebuild_rule_cards()
        self._recompute_preview()

    def _clear_workspace_filter(self) -> None:
        self._reset_all_filters()
        self.filter_cleared.emit()

    def _apply_filters_to_workspace(self) -> None:
        if self._full_df is None or self._full_df.empty:
            return

        for rule in self._rules:
            if not rule.enabled or rule.kind != "time":
                continue
            if rule.params.get("mode") != TIME_MODE_START_IN_RANGE:
                continue

            start_date = QDate.fromString(str(rule.params.get("start", "")), "yyyy-MM-dd")
            end_date = QDate.fromString(str(rule.params.get("end", "")), "yyyy-MM-dd")
            if start_date.isValid() and end_date.isValid() and start_date > end_date:
                if rule.rule_id == self._selected_rule_id:
                    self.lbl_time_warning.setVisible(True)
                self.lbl_bar_status.setText(
                    "● Filter tidak diterapkan: Start Date tidak boleh setelah End Date."
                )
                self.lbl_matched_pct.setText(
                    "Perbaiki rentang tanggal sebelum menerapkan filter."
                )
                return

        filtered_df, stats = evaluate_filter_rules(self._full_df, self._rules)
        cnt = self.active_filter_count()
        summary = (
            f"Keeping {stats['kept_cases']:,} / {stats['total_cases']:,} cases ({stats['pct']:.1f}%)"
        )
        self.filter_applied.emit(filtered_df, cnt, summary)


__all__ = ["FilterRule", "FiltersPage", "evaluate_filter_rules"]